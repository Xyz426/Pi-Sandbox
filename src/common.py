import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PRIVATE = ('.aws', '.kube', '.ssh')
PROTECTED = (*PRIVATE, '.config/pi-safe', '.local/bin', '.pi')
ACCOUNT_KEYS = ('region', 'account_id', 'role_name', 'agent_profile', 'sso_profile')
NAME = re.compile(r'[A-Za-z0-9_-]+')


def multi(aws):
    return 'accounts' in aws


def accounts(aws):
    # The single-account form is one account published as the [default] profile.
    if multi(aws):
        return aws['accounts']
    return [dict({k: aws.get(k) for k in ACCOUNT_KEYS}, name='default')]


def clusters(kube):
    if 'clusters' in kube:
        return kube['clusters']
    return [{'context': kube.get('context'), 'namespace': kube.get('namespace'), 'account': 'default'}]


def load(kubeconfig=True):
    cfg = json.loads((ROOT / 'config.json').read_text())
    tools = json.loads((ROOT / 'tools.json').read_text())
    aws, kube = cfg['aws'], cfg['kubernetes']
    names = []
    if aws['enabled']:
        accts = accounts(aws)
        names = [a.get('name') for a in accts]
        if not tools['aws'] or not accts or not all(a.get(k) for a in accts for k in ACCOUNT_KEYS):
            sys.exit('Configure AWS and rerun install.sh if AWS CLI is missing.')
        if (len(set(names)) != len(names) or not all(isinstance(n, str) and NAME.fullmatch(n) for n in names)
                or (multi(aws) and 'default' in names)):
            sys.exit('AWS account names must be unique, use A-Z a-z 0-9 _ - and not be "default".')
    if kube['enabled']:
        items = clusters(kube)
        contexts = [c.get('context') for c in items]
        if not (aws['enabled'] and tools['kubectl'] and items and all(contexts)
                and len(set(contexts)) == len(contexts)
                and all(c.get('namespace') and c.get('account') in names for c in items)
                and (not kubeconfig or (ROOT / 'sandbox-kubeconfig').is_file())):
            sys.exit('EKS requires AWS, kubectl, a context, namespace and account per cluster, '
                     'and sandbox-kubeconfig.')
    return cfg, tools


def atomic_write(dest, text):
    out = tempfile.NamedTemporaryFile(dir=dest.parent, mode='w', delete=False)
    path = Path(out.name)
    try:
        with out:
            out.write(text)
        os.replace(path, dest)
    finally:
        path.unlink(missing_ok=True)


def aws_config(aws):
    # Regions live in the config file; a global AWS_REGION would override every profile.
    return ''.join(f"[profile {a['name']}]\nregion = {a['region']}\n" for a in accounts(aws))


def workspace(cwd, home):
    if (cwd in (Path('/'), home.parent, home, home / '.local', home / '.config')
            or any(cwd.is_relative_to((home / p).resolve()) for p in PROTECTED)):
        raise ValueError(f'Unsafe workspace: {cwd}')


def profile(cfg):
    s = cfg['sandbox']
    inherit = s.get('inherit_codex_workspace', True)
    if not isinstance(inherit, bool):
        raise ValueError('sandbox.inherit_codex_workspace must be true or false')
    agent = '~/.pi/agent'
    rules = {agent: 'write', '~/.config/pi-safe': 'read', '~/.local/bin': 'read'}
    for item in ('bin', 'extensions', 'git', 'install', 'skills', 'settings.json'):
        rules[f'{agent}/{item}'] = 'read'
    for path in [f'~/{p}' for p in PRIVATE] + s['deny_read']:
        rules[path] = 'deny'
    for path in s['extra_read_only']:
        rules.setdefault(path, 'read')
    if not inherit:
        cwd = Path.cwd().resolve()
        for path, mode in rules.items():
            if mode != 'write' and cwd.is_relative_to(Path(path).expanduser().resolve()):
                raise ValueError(f'Protected workspace: {cwd}')
        # An explicit worktree root can re-enable Codex's Git metadata guard.
        if not any(cwd.is_relative_to(Path(p).expanduser().resolve()) for p in s['extra_writable']):
            rules[str(cwd)] = 'write'
    for path in s['extra_writable']:
        target = Path(path).expanduser().resolve()
        for name, mode in rules.items():
            guarded = Path(name).expanduser().resolve()
            if mode != 'write' and (target.is_relative_to(guarded) or guarded.is_relative_to(target)):
                raise ValueError(f'Conflicting writable path: {path}')
        rules[path] = 'write'
    if any(not p.startswith(('~/', '/')) for p in rules):
        raise ValueError('Use absolute paths or ~/ paths.')
    paths = ','.join(f'{json.dumps(k, ensure_ascii=False)}="{v}"' for k, v in rules.items())
    network = 'true' if s['network_access'] is True else 'false'
    base = 'extends=":workspace",' if inherit else ''
    if not inherit:
        paths = '":root"="read",":tmpdir"="write",":slash_tmp"="write",' + paths
    return 'permissions.safe={%sfilesystem={%s},network={enabled=%s}}' % (base, paths, network)


def environment(cfg, root):
    aws = cfg['aws']
    env = {k: os.environ[k] for k in ('HOME', 'PATH', 'TERM') if k in os.environ}
    # Child tools already run inside the sandbox; avoid nesting the launcher.
    env['PATH'] = os.pathsep.join(p for p in os.get_exec_path() if p != str(root / 'bin'))
    env.update(AWS_CONFIG_FILE=os.devnull, AWS_EC2_METADATA_DISABLED='true',
               AWS_SHARED_CREDENTIALS_FILE=os.devnull, KUBECONFIG=os.devnull,
               PI_SAFE_ACTIVE='1')
    if aws['enabled']:
        env['AWS_SHARED_CREDENTIALS_FILE'] = str(root / 'credentials')
        if multi(aws):
            env['AWS_CONFIG_FILE'] = str(root / 'aws-config')
        else:
            env.update(AWS_REGION=aws['region'], AWS_DEFAULT_REGION=aws['region'])
    if cfg['kubernetes']['enabled']:
        env['KUBECONFIG'] = str(root / 'sandbox-kubeconfig')
    if cfg['pi']['clipboard_osc52']:
        env['PI_CLIPBOARD_OSC52'] = '1'
    return env


def sandbox(cfg, tools, command):
    try:
        workspace(Path.cwd().resolve(), Path.home().resolve())
        args = [tools['codex'], 'sandbox', '-c', profile(cfg), '-P', 'safe', '--']
    except ValueError as error:
        sys.exit(str(error))
    if cfg['aws']['enabled'] and multi(cfg['aws']):
        atomic_write(ROOT / 'aws-config', aws_config(cfg['aws']))
    sys.exit(subprocess.call(args + command, env=environment(cfg, ROOT)))
