"""Local regression tests using fictional pages and an in-memory SFTP responder."""
from unittest.mock import patch
import unittest
import json
import fixture as f
import publish as p
from audit_page import scan
from dashboard import MASK, clean
from snapshot import build
import test_offline


class Safety(unittest.TestCase):
    def setUp(self):
        self.env = test_offline.Offline()
        self.env.setUp()
        self.addCleanup(self.env.doCleanups)
        self.d=f.data()
        self.raw=f.raw(self.d)
        self.env.src.write_bytes(self.raw)
        self.page=build(self.raw,'dashboard',f.NOW)[1]
        self.preview=self.env.root/'preview.html'
        self.pin=p.digest(self.page)
        self.env.configure(profile='dashboard',approved_sha256=self.pin)

    def test_redaction_paths_contacts_and_encoded_variants(self):
        for s in ('/root/fake/file.txt','/mnt/demo','/data/project','./demo/file','../fictional.txt',
                  'tmp/fake/file','~/example','/opt/demo','%252Fhome%252Ffictional','file:///example',
                  r'parent\child\file.test',r'\temp\sample',r'D:\folder\demo','D:/folder/demo',
                  'someone&#64;example.invalid','someone [at] example [dot] invalid','账号: example',
                  '192[.]0[.]2[.]1','2001:db8::1','192.0.2. 5','::1','tel: 555-0100',
                  'AUTH: example','se\u200bcret','key=example','user%2540example.invalid'):
            with self.subTest(text=s):
                self.assertEqual(clean(s),MASK)
        self.assertEqual(clean('演示录制结果 720p，90 天复核'), '演示录制结果 720p，90 天复核')

    def test_final_scan_catches_filter_bypass(self):
        self.assertTrue(scan(self.page,'dashboard')['passed'])
        for inp,category in [('user%2540example.invalid','contact'),('192.0.2.1','address'),
                             ('/root/example','path'),('passphrase: example','credential'),
                             ('user\\u0040example.invalid','contact'),('https://fixture.invalid','unexpected_link')]:
            changed=self.page.replace(b'Subtitle sample 0',inp.encode(),1)
            report=scan(changed,'dashboard')
            self.assertIn(category,report['hits'])
            self.assertNotIn(inp,json.dumps(report))
        self.assertIn('template',scan(self.page.replace(b'<head>',b'<head>added'),'dashboard')['hits'])
        self.assertIn('schema',scan(self.page.replace(b'"mirror":true',b'"extra":true,"mirror":true'),'dashboard')['hits'])
        self.assertIn('unapproved_url',scan(self.page.replace(f.URL.encode(),b'javascript:void(0)'),'dashboard')['hits'])

    def test_scan_blocks_even_approved_page(self):
        bad=self.page.replace(b'Subtitle sample 0',b'/tmp/fictional')
        self.preview.write_bytes(bad)
        self.env.configure(profile='dashboard',approved_sha256=p.digest(bad))
        with patch.object(p,'build',return_value=('2099-02-03 10:00',bad)):
            self.env.run_once('privacy_scan_failed')
        self.assertEqual(self.env.w.sessions,0)
        self.assertIn('path',self.env.status()['audit']['hits'])
        self.assertNotIn('fictional',json.dumps(self.env.status()))

    def test_preview_must_be_identical(self):
        self.env.run_once('reviewed_preview_required')
        self.preview.write_bytes(self.page+b'\n')
        self.env.run_once('reviewed_preview_required')
        self.assertEqual(self.env.w.sessions,0)

    def test_automatic_cannot_bootstrap_with_or_without_pin(self):
        self.preview.write_bytes(self.page)
        for pin in ('',self.pin):
            self.env.configure(profile='dashboard',automatic_dashboard=True,approved_sha256=pin)
            self.env.run_once('first_approval_required')
        self.assertEqual(self.env.w.sessions,0)

    def test_failed_first_commit_and_verify_do_not_authorize(self):
        self.preview.write_bytes(self.page)
        self.env.w.fault='ack'
        self.env.run_once('ssh_disconnected')
        self.assertNotIn('dashboard_approval',self.env.status())
        self.env.run_once('verified','verify')
        self.assertNotIn('dashboard_approval',self.env.status())
        self.env.configure(profile='dashboard',automatic_dashboard=True)
        self.env.run_once('first_approval_required')
        self.env.configure(profile='dashboard',approved_sha256=self.pin)
        self.env.run_once('verified')
        self.assertEqual(self.env.status()['dashboard_approval']['sha256'],self.pin)
        self.assertEqual(self.env.w.opens,1)

    def test_automatic_checks_on_every_revision(self):
        self.preview.write_bytes(self.page)
        self.env.run_once('published')
        self.env.run_once('unchanged')
        before=self.env.w.sessions
        self.env.configure(profile='dashboard',automatic_dashboard=True,identity_file='/fixtures/another')
        self.env.run_once('target_changed')
        self.env.configure(profile='dashboard',automatic_dashboard=True)
        with patch.object(p,'policy_hash',return_value='changed'):
            self.env.run_once('first_approval_required')
        self.d['generated']='2099-02-03 10:01'
        self.d['leads'][0]['title']='somebody@example.invalid'
        self.env.src.write_bytes(f.raw(self.d))
        self.env.configure(profile='dashboard',automatic_dashboard=True,approved_sha256=self.pin)
        self.env.run_once('approval_required')
        self.env.configure(profile='dashboard',automatic_dashboard=True)
        with patch('dashboard.clean',side_effect=lambda s:s):
            self.env.run_once('privacy_scan_failed')
        self.assertEqual(self.env.w.sessions,before)
        self.assertEqual(self.env.w.files[p.LIVE],self.page)
        self.env.run_once('published')
        self.assertNotIn(b'somebody@example.invalid',self.env.w.files[p.LIVE])
        self.assertGreater(self.env.status()['audit']['masked_fields'],0)

    def test_counts_cannot_grant_dashboard_approval(self):
        self.env.configure(profile='counts')
        self.env.run_once('published')
        self.env.configure(profile='dashboard',automatic_dashboard=True)
        self.env.run_once('first_approval_required')
