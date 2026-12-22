"""Small SFTP v3 subset. OpenSSH handles transport and host/user authentication.
Require fsync and POSIX overwrite by name, without a delete-and-replace fallback.
"""
from contextlib import contextmanager
import os
import re
import select
import stat
import struct
import subprocess
import time

from snapshot import Refused

POSIX = b'posix-rename@openssh.com'
FSYNC = b'fsync@openssh.com'
MAX_PACKET = 256 * 1024
BLOCK = 16384


def ssh_argv(alias,user,identity):
    # Lexical validation only. No stat, resolve, tilde or environment expansion.
    if (not isinstance(identity,str) or not re.fullmatch(r'/(?:[A-Za-z0-9._-]+/)+[A-Za-z0-9._-]+',identity)
            or any(x in ('.','..') for x in identity.split('/')) or identity.endswith('.pub')):
        raise Refused('invalid_identity_path')
    if (not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,62}',alias)
        or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,30}',user)
        or user in ('root','admin','administrator','www','nginx','www-data')):
        raise Refused('invalid_destination')
    opts=['BatchMode=yes','StrictHostKeyChecking=yes','UpdateHostKeys=no',
          'IdentityAgent=none','VerifyHostKeyDNS=no','AddKeysToAgent=no','IdentitiesOnly=yes',
          'PreferredAuthentications=publickey','ForwardAgent=no','ForwardX11=no',
          'PermitLocalCommand=no','ClearAllForwardings=yes','ControlMaster=no',
          'ControlPath=none','ConnectTimeout=12','ConnectionAttempts=1',
          'ServerAliveInterval=15','ServerAliveCountMax=2','LogLevel=ERROR']
    return ['/usr/bin/ssh','-T','-s','-l',user,'-i',identity]+['-o'+x for x in opts]+[alias,'sftp']


def u32(n):
    return struct.pack('>I',n)


def field(v):
    return u32(len(v))+v


class Reader:
    def __init__(self, data):
        self.data=data

    def take(self,n):
        if n>len(self.data):
            raise Refused('bad_packet')
        value,self.data=self.data[:n],self.data[n:]
        return value

    def number(self):
        return int.from_bytes(self.take(4),'big')

    def string(self):
        return self.take(self.number())


class Pipe:
    def __init__(self,proc):
        self.rx=proc.stdout.fileno()
        self.tx=proc.stdin.fileno()
        os.set_blocking(self.tx,False)
        self.deadline=time.monotonic()+120

    def wait(self,send):
        if time.monotonic() >= self.deadline:
            raise Refused('timeout')
        r,w,_=select.select([] if send else [self.rx],[self.tx] if send else [],[],
                            max(0,self.deadline-time.monotonic()))
        if not r and not w:
            raise Refused('timeout')

    def receive(self,n):
        chunks=bytearray()
        while len(chunks)<n:
            self.wait(False)
            part=os.read(self.rx,n-len(chunks))
            if not part:
                raise Refused('ssh_disconnected')
            chunks.extend(part)
        return bytes(chunks)

    def exchange(self,packet):
        data=u32(len(packet))+packet
        while data:
            self.wait(True)
            data=data[os.write(self.tx,data):]
        n=int.from_bytes(self.receive(4),'big')
        if not 1<=n<=MAX_PACKET:
            raise Refused('bad_length')
        return self.receive(n)


class SFTP:
    def __init__(self,wire):
        self.wire=wire
        self.seq=0
        r=Reader(wire.exchange(b'\x01'+u32(3)))
        if r.take(1)!=b'\x02' or r.number()!=3:
            raise Refused('requires_sftp3')
        ext={}
        while r.data:
            name=r.string()
            ext[name]=r.string()
        if ext.get(POSIX)!=b'1' or ext.get(FSYNC)!=b'1':
            raise Refused('missing_atomic_extensions')

    def call(self,op,body,expect=101,allow=None):
        self.seq+=1
        r=Reader(self.wire.exchange(bytes([op])+u32(self.seq)+body))
        kind=r.take(1)[0]
        if r.number()!=self.seq:
            raise Refused('unexpected_id')
        if kind==101:
            status=r.number()
            if status==allow:
                return None
            if status:
                raise Refused('sftp_status_'+str(status))
        if kind!=expect:
            raise Refused('unexpected_reply')
        return r

    def mode(self,path,require_root=False):
        r=self.call(7,field(path),105,allow=2)  # LSTAT, no symlink traversal
        if r is None:
            return None
        flags=r.number()
        if flags & 1:
            r.take(8)
        if flags & 2:
            uid = r.number()
            r.number()
        else:
            uid = None
        if require_root and uid != 0:
            raise Refused('untrusted_marker_owner')
        if not flags & 4:
            raise Refused('no_file_mode')
        return r.number()

    def get(self,path,limit):
        m=self.mode(path)
        if m is None:
            return None
        if not stat.S_ISREG(m):
            raise Refused('not_regular')
        handle=field(self.call(3,field(path)+u32(1)+u32(0),102).string())
        result=bytearray()
        try:
            while True:
                count=min(BLOCK,limit+1-len(result))
                r=self.call(5,handle+struct.pack('>Q',len(result))+u32(count),103,allow=1)
                if r is None:
                    return bytes(result)
                data=r.string()
                if not data or len(data)>count or len(result)+len(data)>limit:
                    raise Refused('bad_read_size')
                result.extend(data)
        finally:
            self.call(4,handle)

    def stage(self,path,body):
        # WRITE | CREAT | EXCL. Never truncate an existing file or follow a link.
        handle=field(self.call(3,field(path)+u32(2|8|32)+u32(4)+u32(0o600),102).string())
        try:
            for start in range(0,len(body),BLOCK):
                self.call(6,handle+struct.pack('>Q',start)+field(body[start:start+BLOCK]))
            self.call(10,handle+u32(4)+u32(0o640))  # FSETSTAT
            self.call(200,field(FSYNC)+handle)
        finally:
            self.call(4,handle)
        m=self.mode(path)
        if m is None or not stat.S_ISREG(m) or stat.S_IMODE(m)!=0o640:
            raise Refused('unexpected_file_mode')

    def replace(self,stage,live):
        self.call(200,field(POSIX)+field(stage)+field(live))


def check_identity(settings, user, identity):
    # A host stanza may append identities even with -i and IdentitiesOnly=yes.
    # Fail closed if the effective list includes anything else.
    pairs = [line.split(None,1) for line in settings.splitlines()]
    def values(key):
        return {row[1] for row in pairs if len(row)==2 and row[0]==key}
    if (values('identityfile') != {identity} or values('user') != {user}
            or values('certificatefile') - {'none'}):
        raise Refused('identity_not_exclusive')


@contextmanager
def connect(cfg):
    args=ssh_argv(cfg['ssh_alias'],cfg['restricted_user'],cfg['identity_file'])
    # Only invoked during an authorized live sync/verify. Never log resolved options.
    try:
        resolved=subprocess.run([args[0],'-G']+args[1:],stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=15)
    except subprocess.TimeoutExpired:
        raise Refused('identity_check_failed') from None
    if resolved.returncode:
        raise Refused('identity_check_failed')
    check_identity(resolved.stdout.decode('utf-8','replace'),cfg['restricted_user'],cfg['identity_file'])
    del resolved
    # Never copy debug logs, host details or auth messages to the state file.
    with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL,bufsize=0) as proc:
        try:
            yield SFTP(Pipe(proc))
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
