"""Local-only by default. Only sync and verify can open the configured SFTP subsystem."""
import argparse
from datetime import datetime, timezone, timedelta
import fcntl
from hashlib import sha256
import json
import os
import re
from audit_page import scan
from pathlib import Path
import stat
import sys
import tempfile
import time

from sftp_v3 import connect, ssh_argv
from snapshot import build, LIMIT, SITE_MARK, Refused

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / 'opportunity-radar/reports/aliyun/index.html'
MARK = b'/RADAR_TARGET'
LABEL = b'yunqidoc.xyz radar-v1\n'
INCOMING = b'/incoming'
WEB = b'/www'
LIVE = WEB + b'/index.html'
FAILURE_THRESHOLD = 3
PAGE_LIMIT = 8 * 1024 * 1024


def digest(data):
    return sha256(data).hexdigest() if data is not None else None


def write_file(path, body):
    # The temporary file and its replacement always share a directory.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def config(path):
    if not path.is_file() or path.is_symlink():
        raise Refused('disabled')
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise Refused('invalid_config')
        return dict(pairs)
    cfg = json.loads(path.read_bytes(), object_pairs_hook=unique)
    if not isinstance(cfg, dict) or cfg.get('enabled') is not True:
        raise Refused('disabled')
    if (set(cfg) != {'enabled', 'profile', 'ssh_alias', 'restricted_user', 'approved_sha256', 'automatic_dashboard', 'identity_file'}
            or any(type(v) is not str for k, v in cfg.items() if k not in ('enabled','automatic_dashboard'))
            or type(cfg['automatic_dashboard']) is not bool
            or cfg['profile'] not in ('dashboard', 'counts', 'brief')):
        raise Refused('invalid_config')
    ssh_argv(cfg['ssh_alias'], cfg['restricted_user'], cfg['identity_file'])
    return cfg


def read_source(path):
    if path.is_symlink() or not path.is_file():
        raise Refused('missing_source')
    with path.open('rb') as f:
        return f.read(LIMIT + 1)


def check_target(remote):
    if remote.mode(MARK,require_root=True) != (stat.S_IFREG | 0o444) or remote.get(MARK, 64) != LABEL:
        raise Refused('wrong_target')
    for name in (INCOMING, WEB):
        if not stat.S_ISDIR(remote.mode(name) or 0):
            raise Refused('unsafe_directory')


def policy_hash():
    names = ('publish.py','sftp_v3.py','snapshot.py','dashboard.py','redaction.py',
             'audit_page.py','dashboard.template.html')
    return digest(''.join(digest((ROOT/n).read_bytes()) for n in names).encode())


def send(cfg, state, folder, save, transport, raw, source, now, verify):
    stamp, page = build(raw, cfg['profile'], now)
    wanted = digest(page)
    if len(page) > PAGE_LIMIT:
        raise Refused('page_too_large')
    # Run on the final rendered bytes, before cache, SSH -G or any transfer.
    state['audit'] = scan(page,cfg['profile'])
    if not state['audit']['passed']:
        raise Refused('privacy_scan_failed')
    pin = cfg['approved_sha256']
    dashboard = cfg['profile']=='dashboard'
    manual = dashboard and not cfg['automatic_dashboard']
    if (manual or cfg['profile']=='brief' or pin) and pin != wanted:
        raise Refused('approval_required')
    target = digest(json.dumps([cfg['ssh_alias'],cfg['restricted_user'],cfg['identity_file'],
                                MARK.decode(),INCOMING.decode(),LIVE.decode()]).encode())
    if state.get('target',target) != target:
        raise Refused('target_changed')
    already_reviewed = False
    if dashboard:
        policy = policy_hash()
        approval = state.get('dashboard_approval') or {}
        already_reviewed = (approval.get('target')==target and approval.get('policy')==policy
                            and approval.get('sha256')==wanted)
        if manual:
            preview = folder.parent / 'preview.html'
            if preview.is_symlink() or not preview.is_file() or read_source(preview) != page:
                raise Refused('reviewed_preview_required')
        elif (approval.get('target') != target or approval.get('policy') != policy
              or not re.fullmatch('[a-f0-9]{64}',approval.get('sha256',''))):
            raise Refused('first_approval_required')
    state['target'] = target
    if stamp < max(state.get('last_generated', ''), state.get('pending_generated', '')):
        raise Refused('older_version')
    if (not verify and (not manual or already_reviewed) and not state.get('pending') and wanted == state.get('last_hash')
            and not state.get('failures') and
            timedelta(0) <= now - datetime.fromisoformat(state['last_verified']) < timedelta(hours=6)):
        return 'unchanged'

    def confirmed(h, generated):
        state.update(last_hash=h, last_generated=generated, last_verified=now.isoformat())
        state.pop('pending', None)
        state.pop('pending_generated', None)

    def finish(result):
        confirmed(wanted,stamp)
        # Reading an older pending version or using verify cannot authorize a first sync.
        if manual and not verify:
            state['dashboard_approval'] = dict(target=target,policy=policy,sha256=wanted,
                                               confirmed_at=now.isoformat())
        return result

    with transport(cfg) as remote:
        check_target(remote)
        current = remote.get(LIVE, PAGE_LIMIT)
        if current is not None and not current.startswith(SITE_MARK + b'\n'):
            raise Refused('foreign_site')
        if current == page:
            return finish('verified')
        actual = digest(current)
        # Resolve an ambiguous rename before accepting a different next revision.
        if state.get('pending') and actual == state['pending']:
            confirmed(actual, state['pending_generated'])
            save()
        if actual != state.get('last_hash'):
            raise Refused('remote_changed')
        if verify:
            raise Refused('verification_mismatch')
        if current is not None:
            write_file(folder / 'previous.html', current)
        tmp = INCOMING + f'/.radar-{time.time_ns()}-{os.getpid()}.tmp'.encode()
        remote.stage(tmp, page)
        if remote.get(tmp, PAGE_LIMIT) != page:
            raise Refused('stage_mismatch')
        if read_source(source) != raw:
            raise Refused('source_changed')
        if config(folder.parent/'destination.json') != cfg:
            raise Refused('config_changed')
        if dashboard and policy_hash()!=policy:
            raise Refused('policy_changed')
        if remote.get(LIVE, PAGE_LIMIT) != current:
            raise Refused('concurrent_writer')
        # Write ahead of the only operation which can change the visible page.
        state.update(pending=wanted, pending_generated=stamp)
        save()
        remote.replace(tmp, LIVE)
        if remote.get(LIVE, PAGE_LIMIT) != page:
            raise Refused('commit_unconfirmed')
        return finish('published')


def run(action, root=ROOT, source=SOURCE, transport=connect, now=None):
    if action not in ('sync', 'verify'):
        raise Refused('invalid_action')
    now = now or datetime.now(timezone.utc)
    folder = root / 'state'
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_mode & 0o077:
        raise Refused('unsafe_state')
    path = folder / 'status.json'
    with (folder / 'lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 75, 'busy'
        state = json.loads(path.read_bytes()) if path.exists() else {}
        if not isinstance(state, dict):
            raise Refused('invalid_state')

        def save():
            write_file(path, (json.dumps(state, indent=2) + '\n').encode())

        state.update(last_attempt=now.isoformat(), result='running', audit=None)
        save()
        try:
            cfg = config(root / 'destination.json')
            result = send(cfg, state, folder, save, transport, read_source(source),
                          source, now, action == 'verify')
        except Exception as e:
            code = str(e) if isinstance(e, Refused) else (
                'io_error' if isinstance(e, OSError) else 'local_error')
            state.update(result='failed', error=code, failures=state.get('failures', 0)+1)
            if state['failures'] >= FAILURE_THRESHOLD:
                state['alert'] = dict(reason=code, consecutive_failures=state['failures'],
                                      updated=now.isoformat())
            save()
            if state.get('alert'):
                write_file(folder/'attention.txt',
                           f"ALERT {state['failures']} consecutive failures  {code}  {now.isoformat()}\n".encode())
            return 1, code
        state.update(result=result, failures=0, last_success=now.isoformat())
        state.pop('error', None)
        was_alerting=state.pop('alert', None)
        save()
        if was_alerting:
            write_file(folder/'attention.txt',f"OK  {result}  {now.isoformat()}\n".encode())
        return 0, result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('preview','audit','sync','verify','status'))
    parser.add_argument('--profile', choices=('dashboard','brief','counts'))
    args = parser.parse_args()
    if args.action != 'preview' and args.profile:
        parser.error('--profile is only available for preview')
    if args.action == 'audit':
        data = read_source(ROOT/'preview.html')
        report = scan(data,'dashboard')
        print(json.dumps(report,indent=2))
        if not report['passed']:
            return 1
        _, rebuilt = build(read_source(SOURCE),'dashboard',datetime.now(timezone.utc))
        if rebuilt != data:
            raise Refused('preview_outdated')
        print('identical_to_sync_input')
        return 0
    if args.action == 'preview':
        _, page = build(read_source(SOURCE), args.profile or 'dashboard', datetime.now(timezone.utc))
        report = scan(page,args.profile or 'dashboard')
        print(json.dumps(report,indent=2))
        if not report['passed']:
            raise Refused('privacy_scan_failed')
        write_file(ROOT / 'preview.html', page)
        print('preview.html  SHA256', digest(page))
        return 0
    if args.action == 'status':
        path = ROOT / 'state/status.json'
        if not path.is_file():
            print('never_run')
            return 0
        state=json.loads(path.read_bytes())
        print(json.dumps(state,indent=2))
        return 1 if state.get('alert') else 0
    code, message = run(args.action)
    if code == 1:
        alert = json.loads((ROOT/'state/status.json').read_bytes()).get('alert')
        if alert:
            print('ALERT: consecutive failures',alert['consecutive_failures'],message,file=sys.stderr)
    print(message)
    return code


if __name__ == '__main__':
    os.umask(0o077)
    try:
        sys.exit(main())
    except Refused as exc:
        sys.exit(str(exc))
    except Exception:
        sys.exit('local_state_or_input_error')
