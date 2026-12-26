"""Build the public, English UMBRA case assets from the reviewed local sources."""
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
src = root.parent / 'output/umbra'
target = root / 'public/umbra'
reports = src / 'reports'
qa = json.loads((reports/'final-qa.json').read_text())
approved = json.loads((reports/'source-media.json').read_text())

def check(condition, reason):
    if not condition:
        raise ValueError(reason)

check(qa['passed'] and qa['shots'][2]['filename']=='S03_moon_B.mp4','Expected verified B cut')
target.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir=target.parent.parent) as work:
    tmp = Path(work)
    for source, name, duration in [
        (src/'UMBRA.mp4','umbra.mp4',20),
        (src/'initial/S03_moon_A.mp4','moon-a.mp4',4),
        (src/'initial/S03_moon_B.mp4','moon-b.mp4',4)]:
        expected = qa if duration==20 else approved[source.name]
        check(hashlib.sha256(source.read_bytes()).hexdigest()==expected['sha256'],'Source changed')
        dest = tmp/name
        subprocess.run(['ffmpeg','-nostdin','-v','error','-i',source,'-map','0:v:0','-map','0:a:0',
            '-map_metadata','-1','-vf',('setsar=1' if duration==20 else 'scale=1280:720,setsar=1'),
            '-c:v','h264_videotoolbox','-allow_sw','1','-b:v','3000k','-profile:v','high',
            '-bf','0','-pix_fmt','yuv420p','-g','24','-c:a','copy','-movflags','+faststart',dest],check=True)
        meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_streams','-of','json',dest]))
        v,a=meta['streams']
        check(v['codec_name']=='h264' and int(v['nb_read_frames'])==24*duration,'Picture frames')
        check(v['height']==(1080 if duration==20 else 720) and v['avg_frame_rate']=='24/1','Web dimensions')
        check(a['codec_name']=='aac' and a['channels']==2 and int(a['sample_rate'])==48000,'Sound format')
        check(all(float(t['start_time'])==0 and float(t['duration'])==duration for t in (v,a)),'A/V duration')
        data=dest.read_bytes()
        check(len(data)<25*1024*1024 and 0<data.find(b'moov')<data.find(b'mdat'),'Streaming layout')
        print(name,len(data),'bytes',v['nb_read_frames'],'frames')
    for name in ['initial.png','final.png','delivery-report.csv','exceptions.csv','shot-list.csv','reviewed-outputs.csv']:
        shutil.copyfile(reports/name,tmp/name)
    shutil.copyfile(src/'cover.jpg',tmp/'cover.jpg')
    for file in tmp.iterdir():
        file.replace(target/file.name)
