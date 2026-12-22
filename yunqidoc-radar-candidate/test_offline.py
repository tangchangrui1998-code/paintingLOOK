"""Synthetic snapshots, in-memory SFTP packets, no sockets, credentials or SSH."""
from contextlib import contextmanager
from datetime import datetime, timedelta
import json
import plistlib
import stat
import tempfile
import unittest
from unittest.mock import patch

import publish as p
import sftp_v3 as v
from snapshot import BEIJING, SOURCE_MARK, START, Refused, build

NOW = datetime(2099, 2, 3, 10, tzinfo=BEIJING)


def sample(minute=0, topic='虚构样例', verdict='观察', private='虚构内部策略'):
    d = dict(mirror=True, today='2099-02-03', generated=f'2099-02-03 09:{minute:02}',
             reviews=[dict(date='2099-02-03', decision='示例结论',
                           items=[dict(topic=topic, problem='示例问题', verdict=verdict,
                                       payment=private, links=['https://example.invalid'])])],
             leads=[dict(text='someone@example.invalid', memo=private)],
             validation=dict(channel=private), needs=[1,2], products=[3], cases=[])
    return SOURCE_MARK + START + json.dumps(d).encode() + b'</script></html>'


class MemoryWire:
    """Respond to actual v3 client requests. No remote process or local SFTP daemon."""
    def __init__(self):
        self.files = {p.MARK:p.LABEL}
        self.modes = {p.MARK:stat.S_IFREG | 0o444, b'/www':stat.S_IFDIR, b'/incoming':stat.S_IFDIR}
        self.opens = self.renames = self.sessions = 0
        self.marker_uid=0
        self.flushed = set()
        self.fault = ''
        self.before_commit = None

    @contextmanager
    def session(self, cfg):
        self.sessions += 1
        yield v.SFTP(self)

    def exchange(self, packet):
        r = v.Reader(packet)
        op = r.take(1)[0]
        u, s = v.u32, v.field
        if op == 1:
            assert r.number() == 3
            return b'\x02'+u(3)+s(v.FSYNC)+s(b'1')+(
                b'' if self.fault == 'extension' else s(v.POSIX)+s(b'1'))
        seq = r.number()

        def reply(kind, body):
            return bytes([kind])+u(seq)+body

        def status(code=0):
            return reply(101, u(code)+s(b'')+s(b''))

        path = r.string()
        if op == 7:
            if path not in self.modes:
                return status(2)
            uid=self.marker_uid if path==p.MARK else 1001
            return reply(105, u(15)+bytes(8)+u(uid)+bytes(4)+u(self.modes[path])+bytes(8))
        if op == 3:
            flags = r.number()
            if flags != 1:
                assert flags == 42 and path.startswith(b'/incoming/.radar-')
                assert r.number() == 4 and r.number() == 0o600
                if path in self.files:
                    return status(4)
                self.opens += 1
                self.files[path] = b''
                self.modes[path] = stat.S_IFREG | 0o600
            return reply(102,s(path))
        if op in (5,6):
            off = int.from_bytes(r.take(8),'big')
            if op == 5:
                part = self.files[path][off:off+r.number()]
                if self.fault == 'corrupt' and path.startswith(b'/incoming/') and part:
                    part = b'!' + part[1:]
                return reply(103,s(part)) if part else status(1)
            assert off == len(self.files[path])
            chunk = r.string()
            if self.fault == 'partial':
                self.files[path] += chunk[:2]
                raise OSError('fictional private string')
            self.files[path] += chunk
        elif op == 4:
            pass
        elif op == 10:
            assert r.number() == 4
            self.modes[path] = stat.S_IFREG | r.number()
        elif op == 200 and path == v.FSYNC:
            if self.fault == 'flush':
                return status(3)
            self.flushed.add(r.string())
            if self.before_commit:
                self.before_commit()
        elif op == 200 and path == v.POSIX:
            source, dest = r.string(), r.string()
            assert source in self.flushed and dest == p.LIVE
            if self.fault == 'rename':
                return status(4)
            self.files[dest] = self.files.pop(source)
            self.modes[dest] = self.modes.pop(source)
            self.renames += 1
            if self.fault == 'ack':
                raise Refused('ssh_disconnected')
        else:
            raise AssertionError(op)
        return status()


class Offline(unittest.TestCase):
    def setUp(self):
        for name in ('subprocess.Popen','socket.socket','socket.create_connection','socket.getaddrinfo'):
            guard = patch(name, side_effect=AssertionError('offline'))
            mock = guard.start()
            self.addCleanup(guard.stop)
            self.addCleanup(mock.assert_not_called)
        tmp = tempfile.TemporaryDirectory(dir=p.ROOT)
        self.addCleanup(tmp.cleanup)
        self.root = p.Path(tmp.name)
        self.src = self.root / 'fixture'
        self.src.write_bytes(sample())
        self.cfg = self.root / 'destination.json'
        self.configure()
        self.w = MemoryWire()

    def configure(self, **changes):
        cfg = dict(enabled=True, ssh_alias='fake-alias',restricted_user='fixture_only',
                   identity_file='/fixtures/demo_identity',profile='counts',automatic_dashboard=False,approved_sha256='')
        cfg.update(changes)
        self.cfg.write_text(json.dumps(cfg))

    def run_once(self, expected, action='sync', now=NOW):
        code, result = p.run(action, self.root, self.src, self.w.session, now)
        self.assertEqual(result,expected)
        self.assertEqual(code,0 if expected in ('published','verified','unchanged')
                         else 75 if expected=='busy' else 1)

    def status(self):
        return json.loads((self.root/'state/status.json').read_text())

    def test_no_raw_fields(self):
        _, body = build(sample(), 'counts', NOW)
        for x in ('<script','示例结论','虚构样例','示例问题','内部策略','example.invalid','payload'):
            self.assertNotIn(x,body.decode())
        self.assertIn('观察 1',body.decode())
        self.assertEqual(body,build(sample(private='other'),'counts',NOW)[1])

    def test_reviewed_brief(self):
        self.src.write_bytes(sample(topic='<b>测试</b>'))
        body = build(self.src.read_bytes(),'brief',NOW)[1]
        self.assertIn('&lt;b&gt;',body.decode())
        self.assertNotIn('内部策略',body.decode())
        self.configure(profile='brief')
        self.run_once('approval_required')
        self.assertEqual(self.w.sessions,0)
        self.configure(profile='brief', approved_sha256=p.digest(body))
        self.run_once('published')
        self.src.write_bytes(sample(5))
        self.run_once('approval_required')

    def test_brief_screening(self):
        for topic in ('user@example.invalid', 'https://example.invalid','192.0.2.1','密码'):
            with self.assertRaisesRegex(Refused,'text_review_required'):
                build(sample(topic=topic),'brief',NOW)

    def test_bad_inputs(self):
        for raw in (sample()[:-6], sample().replace(b'true',b'false'),
                    sample(verdict='其他'),sample().replace(b'2099-02-03',b'2099-02-01',1),
                    SOURCE_MARK+START+b'[]</script></html>'):
            with self.assertRaises(Refused):
                build(raw,'counts',NOW)
        for hours in (-2,37):
            self.run_once('stale_source',now=NOW+timedelta(hours=hours))
        self.assertEqual(self.w.sessions,0)

    def test_config_and_template(self):
        with (p.ROOT/'local.yunqidoc.radar.plist.template').open('rb') as f:
            job = plistlib.load(f)
        self.assertTrue(job['Disabled'])
        self.assertFalse(job['RunAtLoad'])
        self.assertEqual(job['WatchPaths'],[str(p.SOURCE)])
        self.assertEqual(job['ProgramArguments'][-2:],[str(p.ROOT/'publish.py'),'sync'])
        self.cfg.write_bytes((p.ROOT/'destination.example.json').read_bytes())
        self.run_once('disabled')
        self.cfg.unlink()
        self.run_once('disabled')
        for pair in (('fake','root'),('-opt','ok'),('me@host','ok'),('fake','')):
            self.configure(ssh_alias=pair[0],restricted_user=pair[1])
            self.run_once('invalid_destination')
        self.assertEqual(self.w.sessions,0)

    def test_ssh_argv(self):
        a=v.ssh_argv('fake-alias','fixture_only','/fixtures/demo_identity')
        self.assertEqual(a[-2:],['fake-alias','sftp'])
        self.assertEqual(a[a.index('-l')+1],'fixture_only')
        for opt in ('StrictHostKeyChecking=yes','BatchMode=yes','UpdateHostKeys=no',
                    'ControlPath=none','PreferredAuthentications=publickey','ForwardAgent=no'):
            self.assertIn('-o'+opt,a)

    def test_first_change_cache_and_audit(self):
        self.run_once('verification_mismatch','verify')
        self.assertFalse(self.w.opens)
        self.run_once('published')
        old = self.w.files[p.LIVE]
        self.src.write_bytes(sample(private='unpublished change'))
        self.run_once('unchanged')
        self.assertEqual(self.w.sessions,2)
        self.run_once('verified',now=NOW+timedelta(hours=7))
        self.assertEqual(self.w.opens,1)
        self.src.write_bytes(sample(1))
        self.run_once('published')
        self.assertEqual((self.root/'state/previous.html').read_bytes(),old)
        self.assertEqual(self.w.modes[p.LIVE]&0o777,0o640)
        self.src.write_bytes(sample())
        self.run_once('older_version')
        self.assertEqual(self.w.renames,2)

    def test_guardrails(self):
        self.w.fault='extension'
        self.run_once('missing_atomic_extensions')
        self.w.fault=''
        self.w.files[p.MARK]=b'wrong'
        self.run_once('wrong_target')
        self.w.files[p.MARK]=p.LABEL
        self.w.modes[b'/www']=stat.S_IFLNK
        self.run_once('unsafe_directory')
        self.w.modes[b'/www']=stat.S_IFDIR
        self.w.modes[p.LIVE]=stat.S_IFLNK
        self.run_once('not_regular')
        self.w.modes[p.LIVE]=stat.S_IFREG
        self.w.files[p.LIVE]=b'old unrelated page'
        self.run_once('foreign_site')
        self.w.files[p.LIVE]=p.SITE_MARK+b'\nunknown'
        self.run_once('remote_changed')
        self.assertFalse(self.w.opens)

    def test_lock(self):
        folder=self.root/'state'
        folder.mkdir(mode=0o700)
        with (folder/'lock').open('a') as f:
            p.fcntl.flock(f,p.fcntl.LOCK_EX)
            self.run_once('busy')
        self.assertFalse(self.w.sessions)

    def test_failure_preserves_live_and_recovers(self):
        self.run_once('published')
        old=self.w.files[p.LIVE]
        self.src.write_bytes(sample(4))
        for fault, reason in [('partial','io_error'), ('flush','sftp_status_3'),
                              ('corrupt','stage_mismatch'),('rename','sftp_status_4')]:
            self.w.fault=fault
            self.run_once(reason)
            self.assertEqual(self.w.files[p.LIVE],old)
            self.assertEqual(self.status()['last_hash'],p.digest(old))
        self.assertEqual(self.status()['failures'],4)
        self.assertNotIn('fictional',str(self.status()))
        self.w.fault=''
        self.run_once('published')
        self.assertNotIn('pending',self.status())
        self.assertEqual(self.status()['failures'],0)

    def test_lost_ack(self):
        self.w.fault='ack'
        self.run_once('ssh_disconnected')
        self.assertEqual(self.status()['pending'],p.digest(self.w.files[p.LIVE]))
        self.run_once('verified')
        self.assertNotIn('pending',self.status())
        self.assertEqual(self.w.opens,1)

    def test_new_revision_after_lost_ack(self):
        self.w.fault='ack'
        self.run_once('ssh_disconnected')
        self.src.write_bytes(sample(6))
        self.w.fault=''
        self.run_once('published')
        self.assertEqual(self.w.opens,2)

    def test_concurrent_replacement(self):
        self.run_once('published')
        self.src.write_bytes(sample(2))
        self.w.before_commit=lambda: self.src.write_bytes(sample(3))
        self.run_once('source_changed')
        self.w.before_commit=lambda: self.w.files.update({p.LIVE:b'other'})
        self.run_once('concurrent_writer')
        self.assertEqual(self.w.files[p.LIVE],b'other')
        self.assertEqual(self.w.renames,1)

    def test_manual_pin_and_marker(self):
        self.configure(approved_sha256=p.digest(b'fictional'))
        self.run_once('approval_required')
        self.assertEqual(self.w.sessions,0)
        self.configure()
        self.w.modes[p.MARK]=stat.S_IFREG | 0o666
        self.run_once('wrong_target')
        self.assertEqual(self.w.opens,0)

    def test_retry_after_disconnection(self):
        @contextmanager
        def offline(cfg):
            raise Refused('ssh_disconnected')
            yield
        code, message = p.run('sync',self.root,self.src,offline,NOW)
        self.assertEqual((code,message),(1,'ssh_disconnected'))
        self.run_once('published')
        self.assertEqual(self.w.opens,1)
        self.run_once('verified','verify')
        self.assertEqual(self.w.opens,1)

    def test_target_change(self):
        self.run_once('published')
        self.configure(ssh_alias='other')
        self.run_once('target_changed')
        self.assertEqual(self.w.sessions,1)

    def test_real_layout_and_arguments(self):
        self.assertEqual(p.MARK,b'/RADAR_TARGET')
        self.assertEqual(p.LIVE,b'/www/index.html')
        self.assertEqual(p.INCOMING,b'/incoming')
        a=v.ssh_argv('codex-ecs-chengdu','radar-sync','/fixtures/demo_identity')
        self.assertEqual(a[-2:],['codex-ecs-chengdu','sftp'])
        self.assertEqual(a[a.index('-i')+1],'/fixtures/demo_identity')
        self.assertEqual(a[a.index('-l')+1],'radar-sync')
        self.assertIn('-oIdentityAgent=none',a)
        self.assertIn('-oIdentitiesOnly=yes',a)
        self.run_once('published')
        self.assertTrue(all(x.startswith(b'/incoming/') for x in self.w.flushed))
        self.assertEqual(set(self.w.files),{p.MARK,b'/www/index.html'})

    def test_invalid_identity_and_exclusivity(self):
        for name in ('','../somewhere','~/sample','/tmp/../id','/tmp/test.pub','/tmp/KEY%u','-i'):
            self.configure(identity_file=name)
            self.run_once('invalid_identity_path')
        self.assertFalse(self.w.sessions)
        settings='user radar-sync\nidentityfile /fixtures/demo_identity\n'
        v.check_identity(settings,'radar-sync','/fixtures/demo_identity')
        for extra in ('identityfile /fake/other','certificatefile /fake/other','user other'):
            with self.assertRaisesRegex(Refused,'identity_not_exclusive'):
                v.check_identity(settings+extra,'radar-sync','/fixtures/demo_identity')

    def test_effective_identity_conflict_stops_ssh(self):
        self.configure(ssh_alias='codex-ecs-chengdu',restricted_user='radar-sync')
        cfg=p.config(self.cfg)
        fake=v.subprocess.CompletedProcess([],0,stdout=b'user radar-sync\nidentityfile /fixtures/extra\n')
        with patch.object(v.subprocess,'run',return_value=fake) as check:
            with self.assertRaisesRegex(Refused,'identity_not_exclusive'):
                with v.connect(cfg):
                    self.fail('cannot open SFTP')
        self.assertEqual(check.call_args.args[0][1],'-G')
        self.assertEqual(check.call_args.args[0][-2:],['codex-ecs-chengdu','sftp'])

    def test_legacy_configuration_and_bad_hash(self):
        self.configure()
        doc=json.loads(self.cfg.read_text())
        doc.pop('identity_file')
        self.cfg.write_text(json.dumps(doc))
        self.run_once('invalid_config')
        self.configure(approved_sha256='invalid')
        self.run_once('approval_required')
        self.assertFalse(self.w.sessions)

    def test_marker_owner_and_directory(self):
        self.w.marker_uid=1001
        self.run_once('untrusted_marker_owner')
        self.w.marker_uid=0
        self.w.modes[b'/incoming']=stat.S_IFLNK
        self.run_once('unsafe_directory')
        self.assertFalse(self.w.opens)

    def test_alert_and_recovery(self):
        self.w.fault='partial'
        for _ in range(2):
            self.run_once('io_error')
            self.assertNotIn('alert',self.status())
        self.run_once('io_error')
        self.assertEqual(self.status()['alert']['consecutive_failures'],3)
        self.assertTrue((self.root/'state/attention.txt').read_text().startswith('ALERT 3'))
        self.assertNotIn('fictional',str(self.status()))
        self.w.fault=''
        self.run_once('published')
        self.assertNotIn('alert',self.status())
        self.assertTrue((self.root/'state/attention.txt').read_text().startswith('OK'))

    def test_config_changes_during_upload(self):
        self.w.before_commit=lambda:self.configure(enabled=False)
        self.run_once('disabled')
        self.assertEqual(self.w.renames,0)

    def test_multiblock_and_exclusive(self):
        client=v.SFTP(self.w)
        data=b'X'*(v.BLOCK*2+1)
        path=b'/incoming/.radar-fixed.tmp'
        client.stage(path,data)
        self.assertEqual(client.get(path,len(data)),data)
        with self.assertRaisesRegex(Refused,'sftp_status_4'):
            client.stage(path,b'other')
        self.assertEqual(self.w.files[path],data)


if __name__ == '__main__':
    unittest.main()
