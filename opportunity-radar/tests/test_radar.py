import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import radar
from backend.collectors import sources, feeds


class RadarTest(unittest.TestCase):
    def setUp(self):
        self.db = radar.connect(":memory:")
        self.addCleanup(self.db.close)
        self.now = datetime(2026,12,21,9,tzinfo=radar.UTC)
        self.start = self.now-timedelta(days=7)
        self.row = ('https://example.org/1','2026-12-20T19:00:00+08:00',
                    'Video question', '</script><script>alert(1)</script>', 'open')

    def save(self, rows):
        return radar.store(self.db, 'GitHub',rows,self.start,self.now,"test")

    def test_repeat_updates_state(self):
        self.assertEqual(self.save([self.row,self.row]),(1,1))
        self.assertEqual(self.save([(*self.row[:4],'closed')]),(1,0))
        self.assertEqual(self.db.execute("SELECT state FROM leads").fetchone()[0],'closed')

    def test_wrong_dates(self):
        self.assertEqual(self.save([(self.row[0],radar.stamp(d),*self.row[2:])
                                    for d in (self.start-timedelta(minutes=1),
                                              self.now+timedelta(minutes=1))]),(0,0))

    def test_partial_failure(self):
        def failed(_, *, domain):
            raise TimeoutError("test")
        with patch.object(feeds,'SOURCES',{'GitHub':lambda _, domain: ([self.row],'ok'),'Other':failed}):
            self.assertEqual(radar.collect(self.db,self.now,7),1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM leads").fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT sum(ok) FROM runs").fetchone()[0],1)

    def test_late_and_untrusted_data(self):
        self.save([self.row,('https://example.org/2',radar.stamp(self.start),*self.row[2:])])
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'dashboard.html.in').write_text('__DATA__')
            radar.render(self.db,self.now,root)
            self.assertNotIn('</script>',(root/'reports/index.html').read_text())
            self.assertEqual(len(json.loads((root/'reports/last24h.json').read_text())),1)
            self.assertEqual(len(json.loads((root/'reports/inbox.json').read_text())),2)

    def test_reject_non_web_url(self):
        with self.assertRaises(ValueError):
            self.save([('javascript:alert(1)',*self.row[1:])])

    def test_atom_published_not_updated(self):
        feed=b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
          <title>Video editing</title><link href="https://example.org/new"/>
          <published>2024-01-01T00:00:00Z</published><updated>2026-12-21T08:00:00Z</updated>
          </entry></feed>"""
        with patch.object(sources,'fetch',return_value=feed):
            rows,_=sources.producthunt(self.start)
        self.assertEqual(self.save(rows),(0,0))

    def test_max_three_findings(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'2026-12-21.json'
            path.write_text(json.dumps(dict(decision='ok',coverage='ok',items=[{}]*4)))
            with self.assertRaises(ValueError):
                radar.load_reviews(Path(folder))
