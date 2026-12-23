import json
from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import radar
import sync_aliyun as sync


class SnapshotTest(unittest.TestCase):
    def test_only_finished_report_can_advance(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            (root/'dashboard.html.in').write_text('<html><head></head><script type="application/json" id="payload">__DATA__</script></html>')
            db=radar.connect(':memory:')
            self.addCleanup(db.close)
            now=radar.datetime(2026,12,22,1,tzinfo=radar.UTC)
            path=root/'reports/aliyun/index.html'
            radar.render(db,now,root,finalize=True)
            self.assertFalse(path.exists())
            radar.write(root/'reviews/2026-12-22.json',json.dumps(dict(decision='ok',coverage='test',items=[])))
            radar.render(db,now,root)
            self.assertFalse(path.exists())
            radar.render(db,now,root,finalize=True)
            with patch.object(sync,'SOURCE',path):
                body,generated=sync.snapshot()
            self.assertEqual(generated,'2026-12-22 09:00')
            radar.render(db,now+radar.timedelta(days=1),root,finalize=True)
            self.assertEqual(path.read_bytes(),body)

    def test_config_and_agent(self):
        for host,path in [('-oProxyCommand','/srv/test'),('host','/'),('host','/a/../b'),('host','/a\nput x'),('host','/srv/*')]:
            with self.assertRaises(sync.SyncError):
                sync.target(host,path)
        self.assertIsNone(sync.target('radar','/srv/radar')['port'])
        cfg=plistlib.loads(plistlib.dumps(sync.agent()))
        self.assertEqual(cfg['StartInterval'],300)
        self.assertEqual(cfg['ProgramArguments'][-1],'sync')

    def test_retry_and_dedup(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            cfg=root/'destination.json'
            cfg.write_text(json.dumps(sync.target('example.invalid','/srv/radar')))
            with patch.multiple(sync,DIR=root,CONFIG=cfg,STATUS=root/'status.json'),patch.object(sync,'snapshot',return_value=(b'test','today')),patch.object(sync,'transfer',side_effect=[sync.SyncError('offline'),None]) as upload:
                with self.assertRaises(sync.SyncError):
                    sync.sync()
                self.assertEqual(sync.state()['error'],'offline')
                sync.sync()
                sync.sync()
                self.assertEqual(upload.call_count,2)
                self.assertNotIn('error',sync.state())

    @unittest.skipUnless(Path('/usr/libexec/sftp-server').is_file(),'OpenSSH local server required')
    def test_real_transfer_over_local_pipe(self):
        run=subprocess.run
        def local(args,**kwargs):
            self.assertIn('-oStrictHostKeyChecking=yes',args)
            return run(args[:-1]+['-D','/usr/libexec/sftp-server'],**kwargs)
        with tempfile.TemporaryDirectory() as folder,patch.object(sync.subprocess,'run',local):
            root=Path(folder)
            dest=dict(directory=folder,host='local.invalid',port=None)
            page=root/'index.html'
            for suffix in (b'one',b'two',b'two'):
                blob=sync.MARKER+suffix
                sync.transfer(dest,blob)
                self.assertEqual(page.read_bytes(),blob)
            self.assertEqual(list(root.iterdir()),[page])
            page.write_bytes(b'unrelated site')
            with self.assertRaises(sync.SyncError):
                sync.transfer(dest,blob)
            self.assertEqual(page.read_bytes(),b'unrelated site')
