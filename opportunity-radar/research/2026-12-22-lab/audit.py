"""Reconcile the three local test runs with the independent, synthetic test answers."""
from pathlib import Path
import csv,json,collections as co,xml.etree.ElementTree as ET
from fractions import Fraction
root=Path(__file__).resolve().parent
results=root/'results'
def rows(file):
    with file.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def load(file):
    return json.loads((results/(file+'.json')).read_text())
files=load('files')
names={f['mapped']:f['name'] for f in files}
truth=rows(results/'expected.csv')
ready={t['selected_file'] for t in truth if t['status']=='ready'}
hold={t['shot_id'][1:] for t in truth if t['status'] not in ['ready','outside_plan']}
assert len(ready)==15 and hold=={'05','09','12','14','20'}
def clips(k):return list(ET.parse(results/(k+'.fcpxml')).iter('asset-clip'))
bylower={f['name'].lower():f['name'] for f in files}
def picks(k):return [bylower[t.get('name').split(' — ')[-1]] for t in clips(k)]
assert len(picks('base'))==15 and set(picks('base'))==ready
assert len(picks('double'))==16 and set(picks('double'))-ready=={'S07_T02_final_00001.mp4'}
assert picks('window')==picks('base')
win=next(t for t in clips('window') if 's07_' in t.get('name'))
assert Fraction(win.get('duration')[:-1])==Fraction(3,2) and Fraction(win.get('start')[:-1])==Fraction(1,2)
assert {r['shotName'] for r in load('reshoots')['entries']}==hold
assert [load('circle')[k]['assigned'] for k in ('raw','lower','adjusted')]==[0,23,24]
assert [int(b) for _,b in load('circle-controls')['bind']]==[0,1,1,0,1,0,1,1]
assert {bylower[r['File']] for r in rows(results/'circle-takes.csv') if r['Circled']=='yes'}==ready
prints=rows(results/'letz-prints.csv')
assert len(prints)==15 and {names[t['File']] for t in prints}==ready
assert [t['Shot'] for t in rows(results/'letz-missing.csv')]==['20']
fl=load('letz-filters')
assert fl['toReview']==['200'] and fl['reviewed']==['5','9','12','14']
assert [(t['shot'],t['state'],t['takes'],t['rated']) for t in load('letz-new')['afterNewTake']]==[('7','selected',2,1),('14','reviewed',2,1),('20','shot',1,0)]
sw=load('swarm-batch')
assert len({t['file'] for t in sw})==25
assert co.Counter(t['status'] for t in sw)=={'Accept':15,'Reviewed':1,'Reject':7,'Unreviewed':2}
assert {t['file'] for t in sw if t['status']=='Accept'}==ready
cp=load('swarm-copy')
assert cp['originals']==25 and cp['same'] and set(cp['copies'])==ready
assert not any(b'/Users/' in p.read_bytes() for p in results.iterdir() if p.is_file())
print('PASS | 15 identical selects, 5 holds, 8 naming controls, 3 XML timelines, 3 rescan states, 25 video decisions and copy manifest')
