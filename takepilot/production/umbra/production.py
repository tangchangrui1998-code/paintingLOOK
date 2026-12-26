"""Make and inspect UMBRA shots. No dependency on a production database or API."""
import csv
import hashlib
import io
import json
import re
from pathlib import Path
import subprocess as sp
import sys
import wave

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2] / 'output' / 'umbra'
WORK = ROOT / 'work'
REPORTS = ROOT / 'reports'
WAV = WORK / 'atmosphere.wav'
NAMES = {
    'initial': [
        ('S01_orbit.mp4', 1, 0, 96),
        ('S02_rings_short.mp4', 2, 4, 60),
        ('S03_moon_A.mp4', 3, 8, 96),
        ('S03_moon_B.mp4', 6, 8, 96),
        ('S04_sun_muted.mp4', 4, None, 96),
        ('S050_home.mp4', 5, 16, 96)
    ],
    'repairs': [('S02_rings.mp4', 2, 4, 96), ('S04_sun.mp4', 4, 12, 96)]
}
FF = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y']


def command(*args):
    sp.run([str(v) for v in args], check=True)


def csvfile(path, fields, rows):
    with path.open('w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f, quoting=csv.QUOTE_ALL)
        writer.writerow(fields)
        writer.writerows(rows)


def probe(path, frames=False):
    return json.loads(sp.check_output(['ffprobe', '-v', 'error', '-show_streams', '-show_format',
                                      *(['-show_frames'] if frames else []), '-of', 'json', str(path)]))


def render():
    assert WAV.is_file(), 'Run foley.py first'
    command('clang++', '-std=c++17', '-O3', '-ffast-math', HERE/'umbra.cpp', '-o', WORK/'umbra')
    csvfile(ROOT/'shot-list.csv', ['shot_id', 'min_continuous_seconds', 'sound_required'],
            [('S%02d' % i, 4, 'yes') for i in range(1, 6)])
    for shot in [1, 2, 3, 6, 4, 5]:
        print('Rendering camera', shot, flush=True)
        with sp.Popen([str(WORK/'umbra'), str(shot), '0', '96', '1920'], stdout=sp.PIPE) as source:
            sp.run(FF + ['-f', 'rawvideo', '-video_size', '1920x1080', '-pixel_format', 'rgb24',
                         '-framerate', '24', '-i', 'pipe:0', '-vf',
                         'scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p',
                         '-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709',
                         '-color_trc', 'bt709', '-c:v', 'h264_videotoolbox', '-allow_sw', '1',
                         '-profile:v', 'high', '-b:v', '23M', '-bf', '0', '-g', '24', '-an',
                         str(WORK/f'cam{shot}.mp4')], stdin=source.stdout, check=True)
            if source.wait():
                raise RuntimeError('Renderer stopped early')
    for folder, clips in NAMES.items():
        for name, camera, offset, frames in clips:
            path = ROOT/folder/name
            secs = frames/24
            audio = ['-an'] if offset is None else ['-ss', offset, '-i', WAV, '-map', '0:v:0',
                    '-map', '1:a:0', '-c:a', 'aac', '-b:a', '224k', '-ar', 48000]
            command(*FF, '-i', WORK/f'cam{camera}.mp4', *audio, '-t', secs, '-c:v', 'copy',
                    '-movflags', '+faststart', path)
            print(name, path.stat().st_size, flush=True)


def picture(path):
    result = sp.run(['ffmpeg','-nostats','-hide_banner','-xerror','-i',str(path),
                     '-an','-vf','showinfo','-f','null','-'], stderr=sp.PIPE, check=True, text=True)
    return re.findall(r'plane_checksum:\[([A-F0-9 ]+)\]', result.stderr)


def audio_samples(path):
    encoded = sp.check_output(FF+['-i', str(path), '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 'wav', '-'])
    with wave.open(io.BytesIO(encoded)) as stream:
        assert (stream.getframerate(),stream.getnchannels(),stream.getsampwidth())==(48000,2,2)
        return stream.readframes(stream.getnframes())


def review():
    # Use after visual review. Audio and duration evidence is measured here,
    # whereas version, acceptance and the usable range are editorial decisions.
    hashes, info = {}, {}
    for folder, clips in NAMES.items():
        rows = []
        for name, _, offset, expected in clips:
            path = ROOT/folder/name
            meta = probe(path)
            v = next(s for s in meta['streams'] if s['codec_type']=='video')
            frames = len(picture(path))
            seconds = frames/24
            has_sound = any(s['codec_type']=='audio' for s in meta['streams'])
            peak = 0
            if has_sound:
                pcm = audio_samples(path)
                peak = max(map(abs, memoryview(pcm).cast('h')))
            assert (v['width'], v['height'], v['avg_frame_rate'])==(1920,1080,'24/1')
            assert frames==expected and abs(float(v['duration'])-seconds)<.0001
            assert has_sound==(offset is not None) and (peak>32)==has_sound
            audio = 'yes' if has_sound else 'no'
            hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
            info[name] = dict(frames=frames, seconds=seconds, peak_pcm=peak, audio=audio,
                              sha256=hashes[name], codec=v['codec_name'])
            rows.append([name, 'final', 'approved', '%g'%seconds, audio, '', 'no'])
        csvfile(ROOT/('review.csv' if folder=='initial' else 'repairs.csv'),
                ['filename','version','review','usable_continuous_seconds','sound','shot_id','selected'], rows)
    (WORK/'sha256.json').write_text(json.dumps(hashes, indent=2))
    (REPORTS/'source-media.json').write_text(json.dumps(info, indent=2))
    for name, values in info.items():
        print(name, values['frames'], values['seconds'], values['audio'])


if __name__=='__main__':
    for folder in [WORK, REPORTS, ROOT/'initial', ROOT/'repairs']:
        folder.mkdir(exist_ok=True, parents=True)
    if sys.argv[1:] == ['render']:
        render()
    elif sys.argv[1:] == ['review']:
        review()
    else:
        sys.exit('Usage: production.py render | review')

