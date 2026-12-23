import json
from pathlib import Path
import tempfile
from datetime import date
import unittest
import radar
from backend.reports import intel

class MarketTests(unittest.TestCase):
    def test_ledger(self):
        with tempfile.TemporaryDirectory() as f:
            base=Path(f)
            for name in ('needs','products'): (base/name).mkdir()
            for i in (1,2):
                for folder,row in [('needs',['2026-12-01','Community','topic','未核实付费','test','https://example.org/x']),
                                   ('products',['name','abc',str(i),'product','https://example.org','','','free'])]:
                    (base/folder/f'2026-12-0{i}.jsonl').write_text(json.dumps(row))
            data=intel.load(base,date(2026,12,9),radar.check_url)
            self.assertEqual(len(data['needs']),1)
            self.assertEqual(data['changes'][0]['old'],'1')
            self.assertEqual(data['products'][0]['price'],'2')
            self.assertIn('0 条',intel.week(data))
