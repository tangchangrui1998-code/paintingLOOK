"""Create a portable, offline review folder, without caches or deliberately corrupt files."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED
import hashlib
import json
import sys
from production import command, FF, ROOT, REPORTS, WORK


def stills():
    command(*FF,'-i',ROOT/'UMBRA.mp4','-vf',
            "select='eq(mod(n,32),16)',scale=400:225,tile=3x5:padding=2:color=black",
            '-frames:v','1','-update','1','-q:v','2',REPORTS/'contact.jpg')
    command(*FF,'-ss',1.6,'-i',ROOT/'UMBRA.mp4','-vf','scale=1280:720',
            '-frames:v','1','-update','1','-q:v','2',ROOT/'cover.jpg')


def bundle():
    raw = (REPORTS/'delivery-report.csv').read_bytes()
    for width in (320,390):
        if (REPORTS/f'offline-{width}'/'delivery-report.csv').read_bytes()!=raw:
            raise ValueError('Offline report mismatch')
    files = [ROOT/name for name in ['index.html','UMBRA.mp4','cover.jpg','shot-list.csv','review.csv',
                                   'repairs.csv','cases/results.json']]
    files.extend(REPORTS.rglob('*.png'))
    files.extend(REPORTS.rglob('*.csv'))
    files.extend(REPORTS.rglob('*.json'))
    files.append(REPORTS/'contact.jpg')
    hashes = json.loads((WORK/'sha256.json').read_text())
    for name, expected in hashes.items():
        path, = [p/name for p in [ROOT/'initial',ROOT/'repairs'] if (p/name).is_file()]
        if hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise ValueError('Source changed after review')
        files.append(path)
    checks = [json.loads((REPORTS/p).read_text()) for p in ('final-qa.json','native.json')]
    if not all(q['passed'] and q['sha256']==hashlib.sha256((ROOT/'UMBRA.mp4').read_bytes()).hexdigest()
               for q in checks):
        raise ValueError('Final file does not match QA')
    destination = ROOT.parent/'UMBRA-kit.zip'
    with ZipFile(destination,'w',compression=ZIP_DEFLATED) as pack:
        for path in sorted(files):
            if path.is_symlink() or not path.is_file():
                raise ValueError(path)
            pack.write(path, 'UMBRA/'+path.relative_to(ROOT).as_posix(),
                       compress_type=ZIP_STORED if path.suffix=='.mp4' else ZIP_DEFLATED)
        pack.write(ROOT.parent/'ReelPreflight.html','UMBRA/ReelPreflight.html')
        pack.write(WORK/'sha256.json','UMBRA/reports/source-hashes.json')
        pack.writestr('UMBRA/使用说明.txt', '''UMBRA · ReelPreflight 本地验证包

请先将整个文件夹解压。双击 index.html 播放短片、比较 A/B 版、查看验收记录。也可直接用播放器打开 UMBRA.mp4。

双击 ReelPreflight.html 打开离线工具。
1. 导入根目录的 shot-list.csv，再一次选取 initial 下的 6 个 MP4。工具只读取文件名，无法单靠文件名判断交付。
2. 点 Edit inputs，用 review.csv 替换输出清单。该表包括本地脚本测得的时长和声音，以及本次审片决定。此时有 4 个待处理镜头和 1 个计划外文件。
3. 选 S03 的 B 版，把 S050 手工指派给 S05。保存后应为 3 个可交付。repairs 目录中的 2 个文件分别补足 S02 的时长和 S04 的音轨。
4. 要直接恢复终审，重新打开工具，导入 reports 里的 shot-list.csv 和 reviewed-outputs.csv。预期 5 个镜头全部 Ready。交付报告为 delivery-report.csv。

reports 中的 JSON 由独立媒体核验脚本及播放器测试生成。cases/results.json 为模拟故障记录，包内没有放入故意损坏的媒体。
导出后再关闭页面。离线工具不保存项目，不会自动剪辑或判断画质。
''')
    with ZipFile(destination) as pack:
        if pack.testzip() is not None:
            raise ValueError('Unreadable member')
        print(destination,len(pack.namelist()),'files',destination.stat().st_size,'bytes')


if __name__=='__main__':
    if sys.argv[1:]==['stills']:
        stills()
    elif sys.argv[1:]==['zip']:
        bundle()
    else:
        sys.exit('Usage: bundle.py stills | zip')

