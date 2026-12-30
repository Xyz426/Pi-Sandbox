#!/usr/bin/python3 -I
import configparser
import errno
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, accounts, clusters, load, multi, sandbox
from refresh import matches_role, verify


def decision(code, text):
    return {(0, 'yes'): 'ALLOW', (1, 'no'): 'DENY'}.get((code, text.strip()), 'UNKNOWN')


UNAUTHORIZED = 'UNAUTHORIZED'
# The agent must not change or delete workloads; reads are not probed.
ALLOWED = ()
DENIED = ('delete pods', 'delete deployments.apps', 'delete services', 'patch deployments.apps',
          'update deployments.apps')


def query(*args):
    try:
        p = subprocess.run(args, text=True, capture_output=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return -1, ''
    if p.returncode and 'Unauthorized' in p.stderr:
        return p.returncode, UNAUTHORIZED
    return p.returncode, p.stdout.strip()


def published():
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(ROOT / 'credentials')
    except configparser.Error:
        return set()
    return set(parser.sections())


def identity(aws, tools, account):
    args = [tools['aws'], 'sts', 'get-caller-identity', '--output', 'json']
    if multi(aws):
        args += ['--profile', account['name']]
    code, text = query(*args)
    if code:
        return 'UNKNOWN'
    try:
        verify(account, json.loads(text))
    except (KeyError, TypeError, ValueError):
        return 'MISMATCH'
    return 'OK'


def token(cli, context):
    # Run the context's exec plugin once; kubectl would otherwise start it for every probe.
    code, text = query(cli, 'config', 'view', '--minify', '--raw', '--context', context, '-o', 'json')
    if code:
        return None
    try:
        plugin = json.loads(text)['users'][0]['user']['exec']
        env = dict(os.environ, **{e['name']: e['value'] for e in plugin.get('env') or []})
        out = subprocess.run([plugin['command'], *(plugin.get('args') or [])], env=env,
                             capture_output=True, text=True, timeout=30)
        return json.loads(out.stdout)['status']['token'] if out.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, IndexError, TypeError):
        return None


def probes(tools, cluster, account):
    cli, context = tools['kubectl'], cluster['context']
    bearer = token(cli, context)
    auth = ('--token', bearer) if bearer else ()  # Fall back to per-call exec if the token is unavailable.
    code, user = query(cli, '--context', context, 'auth', 'whoami', '-o', 'jsonpath={.status.userInfo.username}', *auth)
    if user == UNAUTHORIZED:
        return None  # The role has no access entry on this cluster yet.
    if code or not matches_role(account, user):
        return user or 'UNKNOWN'  # Authenticated, but not as this account's restricted role.
    base = (cli, '--context', context, 'auth', 'can-i', '-n', cluster['namespace'])
    answers = [(action, query(*base, *action.split(), *auth)) for action in ALLOWED + DENIED]
    if any(text == UNAUTHORIZED for _, (_, text) in answers):
        return None  # The role has no access entry on this cluster yet.
    return [(action, decision(*answer)) for action, answer in answers]


def read_status(path):
    try:
        try:
            with os.scandir(path):
                return 'ALLOW'
        except NotADirectoryError:
            # Test access without reading contents or waiting for a FIFO writer.
            os.close(os.open(path, os.O_RDONLY | os.O_NONBLOCK))
            return 'ALLOW'
    except FileNotFoundError:
        return 'SKIPPED'
    except OSError as error:
        return 'DENY' if error.errno in (errno.EPERM, errno.EACCES) else 'UNKNOWN'


def check(cfg, tools, startup=False):
    ok = True
    for path in cfg['sandbox']['deny_read']:
        status = read_status(Path(path).expanduser())
        print(f'{path}: {status}')
        ok &= status in ('DENY', 'SKIPPED')

    aws, kube = cfg['aws'], cfg['kubernetes']
    if not aws['enabled']:
        print('Cloud checks disabled')
        return ok
    if startup:
        try:
            (ROOT / 'credentials').lstat()
        except FileNotFoundError:
            print('No agent credentials: skipping cloud checks. Run !pi-check after login.')
            return ok
        except OSError:
            print('Agent credentials UNKNOWN')
            return False
    accts = accounts(aws)
    # In the multi-account form an account pi-aws-login could not verify is simply absent.
    present = published() if multi(aws) else {a['name'] for a in accts}
    active = [a for a in accts if a['name'] in present]
    if not active:
        print('No account published yet: run pi-aws-login in a host terminal first.')
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = dict(zip([a['name'] for a in active], pool.map(lambda a: identity(aws, tools, a), active)))
    for account in accts:
        result = results.get(account['name'], 'SKIPPED')
        label = {'OK': f"{account['role_name']} (identity only)", 'SKIPPED': 'SKIPPED (not published)',
                 'MISMATCH': 'identity mismatch or invalid response'}.get(result, 'identity UNKNOWN')
        print(f"AWS {account['name']}: {label}")
        ok &= result in ('OK', 'SKIPPED')
    if not kube['enabled']:
        return ok
    ready = [c for c in clusters(kube) if results.get(c['account']) == 'OK']
    by_name = {a['name']: a for a in accts}
    with ThreadPoolExecutor(max_workers=8) as pool:
        found = dict(zip([c['context'] for c in ready],
                         pool.map(lambda c: probes(tools, c, by_name[c['account']]), ready)))
    for cluster in clusters(kube):
        name = cluster['context']
        if name not in found:
            print(f"Context {name}: SKIPPED (account {cluster['account']} not verified)")
            continue
        if found[name] is None:
            print(f'Context {name}: SKIPPED (Unauthorized: no EKS access entry for this role)')
            continue
        if isinstance(found[name], str):
            account = by_name[cluster['account']]
            print(f"Context {name}: identity {found[name]} (expected {account['role_name']} in {account['account_id']})")
            ok = False
            continue
        print(f"Context {name}, namespace: {cluster['namespace']}")
        for action, result in found[name]:
            expected = 'ALLOW' if action in ALLOWED else 'DENY'
            print(f'  {action}: {result}' + ('' if result == expected else f' (expected {expected})'))
            ok &= result == expected
    return ok


def preflight(cfg, tools, mode):
    with redirect_stdout(sys.stderr):
        print(f'Pi-Sandbox preflight: {mode}')
        if check(cfg, tools, startup=True):
            return True
        print('WARNING: checks failed; continuing.' if mode == 'warn' else 'Checks failed; Pi not started.')
        return mode == 'warn'


if __name__ == '__main__':
    cfg, tools = load()
    if not os.getenv('PI_SAFE_ACTIVE'):
        sandbox(cfg, tools, [str(Path(__file__).resolve())])
    if sys.argv[1:2] == ['--launch']:
        if not preflight(cfg, tools, sys.argv[2]):
            sys.exit(1)
        os.execv(tools['pi'], [tools['pi'], *sys.argv[3:]])
    sys.exit(0 if check(cfg, tools) else 1)
