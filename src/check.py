#!/usr/bin/python3 -I
import errno
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PRIVATE, ROOT, load, profiles, sandbox
from refresh import matches_role, verify


def decision(code, text):
    return {(0, 'yes'): 'ALLOW', (1, 'no'): 'DENY'}.get((code, text.strip()), 'UNKNOWN')


def query(*args):
    try:
        p = subprocess.run(args, text=True, capture_output=True, timeout=15)
        return p.returncode, p.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return -1, ''


def check(cfg, tools, startup=False):
    ok = True
    for path in PRIVATE:
        try:
            with os.scandir(Path.home() / path):
                status = 'ALLOW'
        except OSError as error:
            status = 'DENY' if error.errno in (errno.EPERM, errno.EACCES) else 'UNKNOWN'
        print(f'~/{path}: {status}')
        ok &= status == 'DENY'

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
    for name, p in profiles(aws).items():
        code, text = query(tools['aws'], 'sts', 'get-caller-identity', '--output', 'json', '--profile', name)
        try:
            verify(p, json.loads(text) if not code else {})
            print(f"AWS {name}: {p['account_id']} / {p['role_name']} (identity only)")
        except (KeyError, TypeError, ValueError, AttributeError):
            print(f'AWS {name}: identity mismatch or UNKNOWN')
            ok = False
    if not kube['enabled'] or not ok:
        return ok
    cli = tools['kubectl']
    default = kube.get('default_context') if 'contexts' in kube else kube['context']
    if query(cli, 'config', 'current-context') != (0, default):
        print(f'Expected Kubernetes current-context: {default}')
        return False
    for name, ctx in kube.get('contexts', {default: kube}).items():
        print(f"Context: {name}, namespace: {ctx['namespace']}")
        if 'contexts' in kube:
            p = aws['profiles'][ctx['aws_profile']]
            code, user = query(cli, 'auth', 'whoami', '--context', name, '-o', 'jsonpath={.status.userInfo.username}')
            if code or not matches_role(p, user):
                print(f"Expected EKS role for {ctx['aws_profile']}; identity mismatch or UNKNOWN")
                ok = False
                continue
        ok &= permissions(cli, name, ctx['namespace'])
    return ok


def permissions(cli, context, ns):
    ok = True
    allowed = ('get pods', 'get pods --subresource=log')
    denied = ('delete pods', 'delete deployments.apps', 'delete services', 'patch deployments.apps',
              'update deployments.apps', 'get secrets', 'list secrets', 'create pods --subresource=exec')

    def probe(action):
        return action, decision(*query(cli, 'auth', 'can-i', '-n', ns, *action.split(), '--context', context))

    with ThreadPoolExecutor(max_workers=4) as pool:
        for action, result in pool.map(probe, allowed + denied):
            expected = 'ALLOW' if action in allowed else 'DENY'
            print(f'{action}: {result}' + ('' if result == expected else f' (expected {expected})'))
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
