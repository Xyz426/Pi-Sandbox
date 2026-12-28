import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PRIVATE = ('.aws', '.kube', '.ssh')
PROTECTED = (*PRIVATE, '.config/pi-safe', '.local/bin', '.pi')


def load():
    cfg = json.loads((ROOT / 'config.json').read_text())
    tools = json.loads((ROOT / 'tools.json').read_text())
    aws, kube = cfg['aws'], cfg['kubernetes']
    if aws['enabled']:
        required = ('region', 'account_id', 'role_name', 'agent_profile', 'sso_profile')
        if not tools['aws'] or not all(aws[k] for k in required):
            sys.exit('Configure AWS and rerun install.sh if AWS CLI is missing.')
    if kube['enabled'] and not (aws['enabled'] and tools['kubectl'] and kube['context']
                                and kube['namespace'] and (ROOT / 'sandbox-kubeconfig').is_file()):
        sys.exit('EKS requires AWS, kubectl, context, namespace and sandbox-kubeconfig.')
    return cfg, tools


def workspace(cwd, home):
    if (cwd in (Path('/'), home.parent, home, home / '.local', home / '.config')
            or any(cwd.is_relative_to((home / p).resolve()) for p in PROTECTED)):
        raise ValueError(f'Unsafe workspace: {cwd}')


def profile(cfg):
    s = cfg['sandbox']
    agent = '~/.pi/agent'
    rules = {agent: 'write', '~/.config/pi-safe': 'read', '~/.local/bin': 'read'}
    for item in ('bin', 'extensions', 'git', 'install', 'skills', 'settings.json'):
        rules[f'{agent}/{item}'] = 'read'
    for path in [f'~/{p}' for p in PRIVATE] + s['deny_read']:
        rules[path] = 'deny'
    for path in s['extra_read_only']:
        rules.setdefault(path, 'read')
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
    return 'permissions.safe={extends=":workspace",filesystem={%s},network={enabled=%s}}' % (paths, network)


def environment(cfg, root):
    aws = cfg['aws']
    env = {k: os.environ[k] for k in ('HOME', 'PATH', 'TERM') if k in os.environ}
    # Child tools already run inside the sandbox; avoid nesting the launcher.
    env['PATH'] = os.pathsep.join(p for p in os.get_exec_path() if p != str(root / 'bin'))
    env.update(AWS_CONFIG_FILE=os.devnull, AWS_EC2_METADATA_DISABLED='true',
               AWS_SHARED_CREDENTIALS_FILE=os.devnull, KUBECONFIG=os.devnull,
               PI_SAFE_ACTIVE='1')
    if aws['enabled']:
        env.update(AWS_REGION=aws['region'], AWS_DEFAULT_REGION=aws['region'],
                   AWS_SHARED_CREDENTIALS_FILE=str(root / 'credentials'))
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
    sys.exit(subprocess.call(args + command, env=environment(cfg, ROOT)))
