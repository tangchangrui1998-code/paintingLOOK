import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import validation as v

class ValidationTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript((v.PROJECT/'schema.sql').read_text())

    def test_privacy_cohort_and_channel(self):
        self.db.executescript("""
          INSERT INTO events VALUES
           ('s1','view','reddit',unixepoch('now','-1 day')),
           ('s1','demo_start','reddit',unixepoch()),
           ('s1','demo_complete','reddit',unixepoch()),
           ('s2','demo_complete','github',unixepoch()),
           ('s3','view','x',unixepoch('now','-31 days'));
          INSERT INTO requests VALUES
           ('nobody@example.invalid','random','unknown','11–50','private text','Yes',1,unixepoch()),
           ('sample@example.invalid','unused','friend','','','Maybe',0,unixepoch('now','-31 days'));
        """)
        rows=[dict(r) for r in self.db.execute(v.QUERY)]
        self.assertEqual([r['channel'] for r in rows],['reddit','unknown'])
        self.assertEqual([rows[0][k] for k in ['visits','started','finished']],[1,1,1])
        self.assertEqual([rows[1][k] for k in ['visits','signups','feedback','testers','yes_19']],[0,1,1,1,1])
        self.assertNotIn('private text',json.dumps(rows))
        self.assertNotIn('example.invalid',json.dumps(rows))
        self.assertEqual(self.db.total_changes,7)
        snap=v.validate({'rows':rows,'synced':'2026-12-22T10:00:00+08:00'})
        self.assertEqual(snap['rows'],rows)

    def test_failure_preserves_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'summary.json'
            path.write_text('previous')
            with patch.object(v,'CACHE',path),patch.object(v,'node_path',return_value='node'),patch.object(v.subprocess,'run',return_value=SimpleNamespace(returncode=1)):
                with self.assertRaises(RuntimeError):
                    v.sync()
            self.assertEqual(path.read_text(),'previous')

    def test_reject_invalid_and_strip_extras(self):
        row=dict.fromkeys(v.COUNTS,0)
        row.update(day='2026-12-22',channel='direct',email='not-for-display')
        snap=dict(rows=[row],synced='2026-12-22T10:00:00+08:00')
        self.assertNotIn('email',v.validate(snap)['rows'][0])
        row['channel']='bad'
        with self.assertRaises(ValueError):
            v.validate(snap)

    def test_discussion_sources(self):
        cases=json.loads((v.ROOT/'intel/reelpreflight.json').read_text())
        self.assertGreaterEqual(len(cases),20)
        self.assertEqual(len(cases),len({r['url'].rstrip('/') for r in cases}))
        self.assertTrue(all(r['url'].startswith('https://') and r['question'].endswith('?') for r in cases))
