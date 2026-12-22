"""Optional macOS publisher. Only a reviewed, one-file snapshot can leave the Mac."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
from tempfile import TemporaryDirectory
from datetime import datetime, timezone, timedelta

from radar import ROOT, write

SOURCE = ROOT/'reports/aliyun/index.html'
DIR = ROOT/'data/aliyun'
CONFIG = DIR/'destination.json'
STATUS = DIR/'status.json'
LABEL = 'local.opportunity-radar.snapshot'
PLIST = Path.home()/'Library/LaunchAgents'/(LABEL+'.plist')
DOMAIN = 'gui/'+str(os.getuid())
MARKER = b'<!-- opportunity-radar-static-v1 -->'
TZ = timezone(timedelta(hours=8))


class SyncError(Exception):
    pass


def target(host, directory, port=None):
    if not re.fullmatch(r'(?:[a-zA-Z0-9_][a-zA-Z0-9_.-]*@)?[a-zA-Z0-9_][a-zA-Z0-9_.-]*',host):
        raise SyncError('请输入 SSH 别名或 用户名@主机，不要填写密码、协议或命令。')
    directory=directory.rstrip('/')
    if not re.fullmatch(r'(/[a-zA-Z0-9_][a-zA-Z0-9_.-]*)+',directory):
        raise SyncError('请填写独立目录的绝对路径，使用英文、数字、点、下划线或短横线。')
    if port is not None and (type(port) is not int or not 1 <= port <= 65535):
        raise SyncError('端口应为 1 到 65535 的整数。')
    return dict(host=host,directory=directory,port=port)


def snapshot():
    if not SOURCE.is_file() or SOURCE.is_symlink():
        raise SyncError('等待第一份完整日报。')
    body=SOURCE.read_bytes()
    if not body.startswith(MARKER) or not body.rstrip().endswith(b'</html>'):
        raise SyncError('快照不完整，不上传。')
    try:
        raw=body.split(b'<script type="application/json" id="payload">',1)[1].split(b'</script>',1)[0]
        data=json.loads(raw)
        if data['mirror'] is not True or data['reviews'][0]['date']!=data['today']:
            raise ValueError()
        return body,data['generated']
    except (KeyError,ValueError,IndexError,TypeError) as exc:
        raise SyncError('快照校验失败，保留服务器原页。') from exc


def sftp(dest, cwd, commands):
    args=['/usr/bin/sftp','-q','-b','-','-oBatchMode=yes','-oStrictHostKeyChecking=yes',
          '-oConnectTimeout=12','-oConnectionAttempts=1','-oServerAliveInterval=15',
          '-oServerAliveCountMax=2']
    if dest['port'] is not None:
        args+=['-P',str(dest['port'])]
    args.append(dest['host'])
    batch='cd '+dest['directory']+'\n'+'\n'.join(commands)+'\n'
    try:
        proc=subprocess.run(args,cwd=cwd,input=batch.encode(),capture_output=True,timeout=90)
    except subprocess.TimeoutExpired:
        raise SyncError('连接超时，检查 VPN 或网络。') from None
    if proc.returncode:
        msg=proc.stderr.lower()
        if b'host key verification failed' in msg or b'identification has changed' in msg:
            raise SyncError('主机指纹未验证或发生变化，请先在终端核实。')
        if b'permission denied' in msg:
            raise SyncError('请检查 SSH 免交互登录和远端目录读写权限。')
        if b'no such file' in msg or b'canonical' in msg:
            raise SyncError('找不到 SFTP 目标目录，请核对路径。')
        raise SyncError('SFTP 失败，请检查 VPN、主机、端口、登录方式和重命名权限。')
    return proc.stdout.decode(errors='replace').splitlines()


def transfer(dest, body):
    # No shell or arbitrary file arguments. Confirm ownership before replacing an index.
    with TemporaryDirectory() as work:
        folder=Path(work)
        listing=sftp(dest,work,['ls -1a'])
        if not {'.','..'}.issubset(listing):
            raise SyncError('无法确认远端目录，停止传输。')
        if 'index.html' in listing:
            sftp(dest,work,['get index.html previous'])
            previous=(folder/'previous').read_bytes()
            if not previous.startswith(MARKER):
                raise SyncError('目标已有其他网站的 index.html，已拒绝覆盖。请使用独立目录。')
            if previous==body:
                return
        (folder/'ready').write_bytes(body)
        remote='.opportunity-radar-upload.tmp'
        sftp(dest,work,['put ready '+remote,'chmod 0644 '+remote,
                        'rename '+remote+' index.html','get index.html verify'])
        if (folder/'verify').read_bytes()!=body:
            raise SyncError('远端文件回读校验未通过，请检查服务器。')


def state():
    if STATUS.is_file():
        return json.loads(STATUS.read_text())
    return {}


def sync(force=False):
    if not CONFIG.exists():
        raise SyncError('同步尚未配置。')
    dest=target(**json.loads(CONFIG.read_text()))
    with (DIR/'run.lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return
        old=state()
        when=datetime.now(TZ).strftime('%Y-%m-%d %H:%M')
        try:
            body,generated=snapshot()
            digest=hashlib.sha256(json.dumps(dest,sort_keys=True).encode()+body).hexdigest()
            if not force and old.get('digest')==digest and not old.get('error'):
                return
            transfer(dest,body)
        except (OSError,SyncError) as exc:
            msg=str(exc) if isinstance(exc,SyncError) else '本地文件或 SFTP 工具不可用。'
            write(STATUS,json.dumps(dict(old,error=msg,attempt=when),ensure_ascii=False))
            raise SyncError(msg) from None
        write(STATUS,json.dumps(dict(digest=digest,generated=generated,success=when)))
        print('已回读核对服务器文件，快照生成于北京时间',generated)


def agent():
    return dict(Label=LABEL,ProgramArguments=['/usr/bin/python3','-B',str(ROOT/'sync_aliyun.py'),'sync'],
                WorkingDirectory=str(ROOT),StartInterval=300,RunAtLoad=True,
                WatchPaths=[str(SOURCE)],ProcessType='Background')


def launch(*args):
    return subprocess.run(['/bin/launchctl',*args],capture_output=True).returncode


def stop():
    service=DOMAIN+'/'+LABEL
    if launch('print',service)==0 and launch('bootout',service)!=0:
        raise SyncError('后台任务未能停止，请检查系统设置。')
    PLIST.unlink(missing_ok=True)


def setup():
    if PLIST.exists():
        raise SyncError('已安装。若要更换目标，请先在菜单中停止。')
    _,generated=snapshot()
    print('待同步快照',generated,'· 包含商机、公开讨论摘录和产品汇总。')
    print('请准备已有访问保护的独立目录。首次确认后将上传，并在 Mac 登录时自动重试。')
    host=input('SSH 别名或 用户名@主机（不要输入密码） > ').strip()
    port=input('SSH 端口，直接回车沿用 SSH 配置 > ').strip()
    directory=input('服务器上的 SFTP 目录，例如 /srv/radar > ').strip()
    dest=target(host,directory,int(port) if port else None)
    print('目标',dest['host'],dest['directory']+'/index.html')
    if input('确认目录受保护并开启自动上传？输入 YES 确认 > ').strip()!='YES':
        print('已取消。')
        return
    DIR.mkdir(parents=True,exist_ok=True,mode=0o700)
    PLIST.parent.mkdir(parents=True,exist_ok=True)
    write(CONFIG,json.dumps(dest))
    write(PLIST,plistlib.dumps(agent()).decode())
    if launch('bootstrap',DOMAIN,str(PLIST))!=0:
        PLIST.unlink(missing_ok=True)
        raise SyncError('系统未能启动任务，请检查 macOS 后台项目权限。')
    print('已启用。后台正在首次尝试，稍后在菜单中查看结果。')


def show():
    print('自动同步', '已运行或等待更新' if launch('print',DOMAIN+'/'+LABEL)==0 else '未启用')
    last=state()
    if last.get('success'):
        print('上次成功',last['success'],'· 快照',last['generated'])
    if last.get('error'):
        print('上次失败',last['attempt'],last['error'])


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('action',nargs='?',default='menu',choices=['menu','sync','status','preview'])
    action=cli.parse_args().action
    if action=='preview':
        body,generated=snapshot()
        print('本地检查通过',generated,len(body),'字节，未联网。')
    elif action=='sync':
        sync()
    elif action=='status':
        show()
    else:
        show()
        choice=input('1 启用自动同步　2 立即重传　3 停止自动同步　回车退出 > ').strip()
        if choice=='1':
            setup()
        elif choice=='2':
            if not PLIST.exists():
                raise SyncError('请先启用自动同步。')
            sync(force=True)
        elif choice=='3':
            stop()
            print('已停止，服务器上的网页保持不变。')


if __name__=='__main__':
    try:
        main()
    except (SyncError,OSError,ValueError,TypeError) as error:
        raise SystemExit(str(error) if isinstance(error,SyncError) else '请检查输入、文件路径及本机权限。')
