#!/usr/bin/python3 -I
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, atomic_write, clusters, load


def token_args(args):
    if not ('eks' in args and 'get-token' in args):
        raise ValueError('not an "aws eks get-token" user')
    kept, skip = [], False
    for arg in args:
        if skip:
            skip = False
            continue
        name = arg.split('=', 1)[0]
        if name in ('--role-arn', '-r'):
            raise ValueError('assumes an extra role; remove --role-arn from the host entry')
        if name == '--profile':
            skip = '=' not in arg
            continue
        kept.append(arg)
    return kept


def entry(kubectl, aws_cli, cluster):
    view = subprocess.run([kubectl, 'config', 'view', '--raw', '--minify', '--flatten',
                           '--context', cluster['context'], '-o', 'json'],
                          capture_output=True, text=True, timeout=30)
    if view.returncode:
        raise ValueError(view.stderr.strip() or 'context not found in host kubeconfig')
    raw = json.loads(view.stdout)
    source = raw['clusters'][0]['cluster']
    exec_ = raw['users'][0]['user'].get('exec')
    if not exec_ or Path(exec_.get('command', '')).name != 'aws':
        raise ValueError('only AWS CLI exec authentication is supported')
    name = cluster['context']
    user = {'exec': {'apiVersion': exec_['apiVersion'], 'command': aws_cli,
                     'args': token_args(exec_.get('args') or []),
                     # Points at this account's section in the sandbox credentials file.
                     'env': [{'name': 'AWS_PROFILE', 'value': cluster['account']}],
                     'interactiveMode': 'Never', 'provideClusterInfo': False}}
    keep = {k: source[k] for k in ('server', 'certificate-authority-data', 'tls-server-name') if k in source}
    return ({'name': name, 'cluster': keep}, {'name': name, 'user': user},
            {'name': name, 'context': {'cluster': name, 'user': name, 'namespace': cluster['namespace']}})


def build(cfg, tools):
    out = {'apiVersion': 'v1', 'kind': 'Config', 'preferences': {}, 'clusters': [], 'users': [], 'contexts': []}
    failed = []
    for cluster in clusters(cfg['kubernetes']):
        try:
            c, u, x = entry(tools['kubectl'], tools['aws'], cluster)
        except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError) as error:
            print(f"Skipped {cluster['context']}: {error}")
            failed.append(cluster['context'])
            continue
        out['clusters'].append(c)
        out['users'].append(u)
        out['contexts'].append(x)
        print(f"Added {cluster['context']} (account {cluster['account']}, namespace {cluster['namespace']})")
    if 'clusters' not in cfg['kubernetes'] and out['contexts']:
        # Single-account form: one cluster, so bare kubectl keeps working as before.
        out['current-context'] = out['contexts'][0]['name']
    # Multi-account form: no current-context, so Pi has to name the cluster like the AWS profile.
    return out, failed


if __name__ == '__main__':
    cfg, tools = load(kubeconfig=False)
    if os.getenv('PI_SAFE_ACTIVE'):
        sys.exit('Run pi-kubeconfig in a host terminal, not inside Pi.')
    if not cfg['kubernetes']['enabled']:
        sys.exit('Enable kubernetes in config.json first.')
    config, failed = build(cfg, tools)
    if not config['contexts']:
        sys.exit('No context generated; nothing written.')
    dest = ROOT / 'sandbox-kubeconfig'
    if dest.exists():
        backup = ROOT / 'sandbox-kubeconfig.bak'
        shutil.copyfile(dest, backup)
        backup.chmod(0o600)
        print(f'Previous file saved as {backup}')
    atomic_write(dest, json.dumps(config, indent=2) + '\n')
    print(f'Wrote {dest}')
    sys.exit(1 if failed else 0)
