"""Conform the verified browser decision list without re-encoding the picture."""
import json
import os
import re
import subprocess as sp
import wave
from pathlib import Path
import numpy as np
import guard
from production import HERE, FF, REPORTS, ROOT, WAV, WORK, audio_samples, command, picture, probe

FINAL = ROOT/'UMBRA.mp4'
SAMPLES = 4*48000
ORDER = ['S01', 'S02', 'S03', 'S04', 'S05']


def require(check, detail):
    if not check:
        raise RuntimeError(detail)


def checked_sources():
    # Recompute the browser's choices from the two exported inputs before accepting a cut list.
    command('node','--input-type=module','-e',r'''
        import fs from 'node:fs'
        import assert from 'node:assert/strict'
        import {parsePlan,parseOutputs} from './takepilot/public/csv.js'
        import {reconcile,reportCSV} from './takepilot/public/checks.js'
        const read = name=>fs.readFileSync('output/umbra/reports/'+name+'.csv','utf8')
        const list = reconcile(parsePlan(read('shot-list')),parseOutputs(read('reviewed-outputs')))
        assert.equal(reportCSV(list),read('delivery-report'))
    ''')
    folders=[ROOT/'initial',ROOT/'repairs']
    audit=guard.verify(REPORTS/'delivery-report.csv',WORK/'sha256.json',folders)
    guard.save(REPORTS/'guard.json',audit)
    require(audit['passed'], 'Independent source checks failed')
    require([c['shot_id'] for c in audit['clips']]==ORDER, 'Shot order')
    paths=[]
    for c in audit['clips']:
        require(re.fullmatch(r'[A-Za-z0-9_-]+\.mp4',c['file']), 'Unexpected clip name')
        path, = [d/c['file'] for d in folders if (d/c['file']).is_file()]
        paths.append(path)
    return paths


def cut(paths):
    choices = WORK/'cut.ffconcat'
    # Strip the source AAC packets before concatenation. Their negative priming
    # timestamps would otherwise shift the entire picture by about 21 ms.
    pictures = []
    for i,p in enumerate(paths):
        v = WORK/f'picture-{i}.mp4'
        command(*FF,'-i',p,'-map','0:v:0','-c:v','copy','-an',v)
        pictures.append(v)
    choices.write_text('ffconcat version 1.0\n'+''.join(
        "file '%s'\nduration 4.000000\n" % p.name for p in pictures))
    # AAC decoders can emit padding beyond the intended four-second edit.
    # Decode the approved MP4s, retain the exact used range and encode once.
    with wave.open(str(WORK/'selected.wav'),'wb') as out:
        out.setparams((2,2,48000,0,'NONE','not compressed'))
        for p in paths:
            data=audio_samples(p)
            require(len(data)>=SAMPLES*4, 'Short decoded sound '+p.name)
            out.writeframes(data[:SAMPLES*4])
    command(*FF,'-f','concat','-safe','1','-i',choices,'-i',WORK/'selected.wav',
            '-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','256k',
            '-metadata','title=UMBRA','-metadata','comment=ReelPreflight local production test',
            '-movflags','+faststart',WORK/'conform.mp4')


def compare_sound(path):
    with wave.open(str(WAV)) as f:
        ref=f.readframes(5*SAMPLES)
    def arrays(raw):
        return np.frombuffer(raw,dtype='<i2').reshape(-1,2).astype(np.float64)/32768
    reference=arrays(ref)
    actual=arrays(audio_samples(path))[:len(reference)]
    require(actual.shape==reference.shape, 'Short program sound')
    # Correlate each channel, each cut and the full clip against the continuous reference.
    def score(a,b):
        return (np.sum(a*b,axis=0)/np.sqrt(np.sum(a*a,axis=0)*np.sum(b*b,axis=0))).tolist()
    overall=score(reference,actual)
    cuts=[]
    for t in range(SAMPLES,5*SAMPLES,SAMPLES):
        r=slice(t-12000,t+12000)
        corr=score(reference[r],actual[r])
        step=float(np.max(np.abs(actual[t]-actual[t-1])))
        cuts.append({'time':t/48000,'correlation':corr,'step':step})
        require(min(corr)>.97 and step<.08,'Discontinuity at %g s'%(t/48000))
    require(min(overall)>.99,'Sound differs from original')
    # Verify there is no global AAC delay using a short, non-repeating burst.
    k=int(14.2*48_000)
    q=reference[k:k+8192,0]
    window=actual[k-2048:k+8192+2048,0]
    lag=int(np.argmax(np.correlate(window,q,mode='valid'))-2048)
    require(lag==0,'Residual audio delay')
    audio_log=sp.run(['ffmpeg','-hide_banner','-nostats','-i',str(path),'-vn',
                      '-af','ebur128=peak=true','-f','null','-'],text=True,stderr=sp.PIPE,check=True).stderr
    loudness=float(re.findall(r'I:\s+([-\d.]+) LUFS',audio_log)[-1])
    peak=float(re.findall(r'Peak:\s+([-\d.]+) dBFS',audio_log)[-1])
    require(peak<-.1 and -24<loudness<-12,'Unexpected audio level')
    return dict(sample_frames=len(reference),stem_correlation=overall,
                cut_windows=cuts,peak_dbtp=peak,integrated_lufs=loudness,delay_samples=lag)


def verify(paths):
    path=WORK/'conform.mp4'
    meta=probe(path,True)
    v,a=meta['streams']
    require((v['codec_name'],v['width'],v['height'],v['avg_frame_rate'],v['pix_fmt'])==
            ('h264',1920,1080,'24/1','yuv420p'),'Delivery picture format')
    require((a['codec_name'],a['sample_rate'],a['channels'])==('aac','48000',2),'Delivery sound format')
    require(all(abs(float(t['duration'])-20)<.001 and float(t['start_time'])==0 for t in (v,a)),
            'Delivery duration or start time')
    pts=[float(f['best_effort_timestamp_time']) for f in meta['frames'] if f['media_type']=='video']
    require(len(pts)==480 and all(abs(t-i/24)<.00001 for i,t in enumerate(pts)), 'Frame sequence')
    decoded=picture(path)
    require(len(decoded)==480,'Missing decoded frames')
    rows=[]
    for i,p in enumerate(paths):
        segment=decoded[96*i:96*i+96]
        source=picture(p)
        require(segment==source,'Different picture in cut '+str(i+1))
        rows.append(dict(shot=ORDER[i],filename=p.name,frame_start=96*i,
                         frame_end=96*i+95,matching_decoded_frames=len(segment)))
    f=path.read_bytes()
    require(0<f.find(b'moov')<f.find(b'mdat'),'MP4 streaming layout')
    facts=dict(passed=True,file=FINAL.name,sha256=guard.digest(path),bytes=len(f),seconds=20,
               dimensions=[1920,1080],fps=24,format='H.264 / AAC',frame_count=len(decoded),
               shots=rows,audio=compare_sound(path))
    os.replace(path,FINAL)
    guard.save(REPORTS/'final-qa.json',facts)
    print(json.dumps(facts,ensure_ascii=False,indent=2))


if __name__=='__main__':
    os.chdir(HERE.parents[2])
    files=checked_sources()
    cut(files)
    verify(files)

