from base64 import b64encode
from hashlib import sha256
import json
import unittest
import dashboard
import fixture as f
import test_offline
from snapshot import build, START, Refused


class Dashboard(unittest.TestCase):
    def page(self,d):
        return build(f.raw(d),'dashboard',f.NOW)[1]

    def test_field_projection(self):
        d=f.data()
        for k in ('leads','needs','reviews','ideas','cases','products','changes'):
            d[k][0]['private']='private fixture'
        d['validation']['rows'][0]['visitor']='private fixture'
        d['weekly'][0][1]='internal user@example.invalid'
        d['reviews'][0]['items'][0]['next']='contact @fictional'
        d['ideas'][0]['test']='secret: [example]'
        d['leads'][0]['excerpt']='see 192.0.2.1'
        html=self.page(d).decode()
        for x in ('example.invalid','private fixture','@fictional','secret:', '192.0.2.1','contact '):
            self.assertNotIn(x,html)
        self.assertIn(dashboard.MASK,html)
        decoded=json.loads(html.split(START.decode())[1].split('</script>')[0])
        self.assertEqual(len(decoded['leads']),126)
        self.assertEqual(len(decoded['reviews']),2)
        self.assertEqual(decoded['validation']['rows'][0]['visits'],5)

    def test_urls(self):
        for v in ('javascript:void(0)','https://localhost/',f.URL+'?unapproved=1',
                  f.URL+'#part','https://github.com.evil.invalid/abc/def','https://user@example.invalid'):
            self.assertEqual(dashboard.link(v),'')
        self.assertEqual(dashboard.link(f.URL),f.URL)
        self.assertEqual(dashboard.link('https://www.reddit.com/r/demo/comments/abc123/omit_me/'),
                         'https://www.reddit.com/r/demo/comments/abc123/')

        self.assertEqual(dashboard.link('https://www.reddit.com/r/demo/comments/abc123/omit_me/def456/'),
                         'https://www.reddit.com/r/demo/comments/abc123/_/def456/')
        self.assertEqual(dashboard.link('https://pika.art/pricing'),'https://pika.art/pricing')
        self.assertEqual(dashboard.link('https://pika.art/pricing?anything=1'),'')

    def test_csp_injection_and_absent_apis(self):
        d=f.data()
        d['reviews'][0]['decision']='</script><script>bad()</script>'
        html=self.page(d)
        self.assertEqual(html.count(b'</script>'),2)
        script=html.split(b'<script>')[1].split(b'</script>')[0]
        self.assertIn(b"'sha256-"+b64encode(sha256(script).digest())+b"'",html)
        for token in (b'fetch(',b'localStorage',b'sessionStorage',b'127.0.0.1',b'innerHTML',
                      b'XMLHttpRequest',b'/refresh',b'/validation',b'__DATA__'):
            self.assertNotIn(token,html)

    def test_invalid_metrics_and_dates(self):
        d=f.data()
        d['validation']['rows'][0]['signups']='private'
        with self.assertRaises(Refused):
            self.page(d)
        d['validation']=None
        self.assertIn(b'"validation":null',self.page(d))
        d['leads'][0]['published']='not a date'
        with self.assertRaises(Refused):
            self.page(d)

    def test_no_date_cap(self):
        d=f.data()
        d['reviews']+= [dict(d['reviews'][1],date='2099-01-%02d'%i) for i in range(31,1,-1)]
        self.assertIn(b'2099-01-02',self.page(d))

    def test_first_pin_and_automatic_opt_in(self):
        case=test_offline.Offline()
        case.setUp()
        self.addCleanup(case.doCleanups)
        d=f.data()
        case.src.write_bytes(f.raw(d))
        case.configure(profile='dashboard')
        case.run_once('approval_required')
        self.assertEqual(case.w.sessions,0)
        (case.root/'preview.html').write_bytes(self.page(d))
        case.configure(profile='dashboard',approved_sha256=sha256(self.page(d)).hexdigest())
        case.run_once('published')
        d['generated']='2099-02-03 10:01'
        case.src.write_bytes(f.raw(d))
        case.run_once('approval_required')
        case.configure(profile='dashboard',automatic_dashboard=True)
        case.run_once('published')
        case.run_once('unchanged')
        self.assertEqual(case.w.opens,2)
