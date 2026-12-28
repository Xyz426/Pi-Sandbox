#!/usr/bin/python3 -I
import errno
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PRIVATE, load, sandbox
from refresh import verify


def decision(code, text):
    return {(0, 'yes'): 'ALLOW', (1, 'no'): 'DENY'}.get((code, text.strip()), 'UNKNOWN')


def query(*args):
    try:
        p = subprocess.run(args, text=True, capture_output=True, timeout=15)
        return p.returncode, p.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return -1, ''


def check(cfg, tools):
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
    code, text = query(tools['aws'], 'sts', 'get-caller-identity', '--output', 'json')
    if code:
        sys.exit('AWS identity UNKNOWN')
    try:
        verify(aws, json.loads(text))
    except (KeyError, TypeError, ValueError):
        sys.exit('AWS identity mismatch or invalid response')
    print(f"AWS role: {aws['role_name']} (identity only)")
    if not kube['enabled']:
        return ok
    cli, ns = tools['kubectl'], kube['namespace']
    if query(cli, 'config', 'current-context') != (0, kube['context']):
        sys.exit('Kubernetes context mismatch or unavailable')
    print(f"Context: {kube['context']}, namespace: {ns}")
    for action in ('get pods', 'get pods --subresource=log', 'delete pods', 'delete deployments.apps',
                   'delete services', 'patch deployments.apps', 'update deployments.apps',
                   'get secrets', 'list secrets', 'create pods --subresource=exec'):
        result = decision(*query(cli, 'auth', 'can-i', '-n', ns, *action.split()))
        print(f'{action}: {result}')
        ok &= result == ('ALLOW' if action.startswith('get pods') else 'DENY')
    return ok


if __name__ == '__main__':
    cfg, tools = load()
    if not os.getenv('PI_SAFE_ACTIVE'):
        sandbox(cfg, tools, [str(Path(__file__).resolve())])
    sys.exit(0 if check(cfg, tools) else 1)
