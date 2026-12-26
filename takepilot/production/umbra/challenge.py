"""Negative controls against the actual cut list. Never change the project clips."""
import csv
import json
import os
import tempfile
from pathlib import Path
from production import ROOT, REPORTS, WORK, csvfile
import guard


def run():
    inputs = ROOT/'initial'
    fresh = ROOT/'repairs'
    report = REPORTS/'delivery-report.csv'
    hashes = WORK/'sha256.json'
    versions = json.loads(hashes.read_text())
    records = []

    def test(case, result, expected):
        actual = set(result.get('errors', []))
        actual.update(issue for clip in result['clips'] for issue in clip['errors'])
        ok = not result['passed'] and expected in actual
        records.append(dict(case=case,expected=expected,actual=sorted(actual),passed=ok))
        if not ok:
            raise ValueError(records[-1])

    for name in ['names-only','initial-report','exceptions']:
        test(name, guard.verify(REPORTS/(name+'.csv'),hashes,[inputs,fresh]), 'not_ready')
    test('repairs_missing',guard.verify(report,hashes,[inputs]),'missing_file')

    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        tmp = Path(tmp)
        # The deliverable filename stays the same. Only the contents change.
        # Even a technically valid, different alternate should fail the previous review.
        alt = tmp/'substitution'
        alt.mkdir()
        for name in versions:
            original = inputs/name if (inputs/name).is_file() else fresh/name
            if name=='S03_moon_B.mp4':
                original=inputs/'S03_moon_A.mp4'
            os.link(original,alt/name)
        test('alternate_in_place_of_B',guard.verify(report,hashes,[alt]),'hash_changed')
        test('two_folders_same_basenames',guard.verify(report,hashes,[inputs,fresh,alt]),'ambiguous_file')

        # The reviewer has incorrectly marked a deficient source as ready.
        with report.open('r',encoding='utf-8-sig',newline='') as f:
            rows=list(csv.reader(f))
        for i,filename,issue in [(2,'S02_rings_short.mp4','video_duration'),(4,'S04_sun_muted.mp4','missing_audio')]:
            draft=[row[:] for row in rows]
            draft[i][2]=filename
            csvfile(tmp/'mistake.csv',draft[0],draft[1:])
            test('false_approval_'+filename,guard.verify(tmp/'mistake.csv',hashes,[inputs,fresh]),issue)

    guard.save(REPORTS/'rejected-edits.json',dict(passed=True,count=len(records),cases=records))
    for r in records:
        print(r['case'],r['actual'])


if __name__=='__main__':
    run()

