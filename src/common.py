import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PRIVATE = ('.aws', '.kube', '.ssh')
PROTECTED = (*PRIVATE, '.config/pi-safe', '.local/bin', '.pi')


def profiles(aws):
    return aws.get('profiles', {'default': aws})


def validate_cloud(aws, kube):
    if not aws['enabled']:
        if kube['enabled']:
            raise ValueError('EKS requires AWS')
        return
    multi = 'profiles' in aws
    items = profiles(aws)
    if multi and (aws.get('default_profile') not in items or not aws.get('sso_session')):
        raise ValueError('Set sso_session and a valid default_profile')
    if not multi and not aws.get('sso_profile'):
        raise ValueError('Set sso_profile')
    for name, p in items.items():
        if not (re.fullmatch(r'[\w][\w.-]*', name, re.ASCII) and name != 'DEFAULT'
                and re.fullmatch(r'[a-z0-9-]+', p.get('region', ''))
                and re.fullmatch(r'[0-9]{12}', p.get('account_id', ''))
                and p.get('agent_profile') and p.get('role_name')):
            raise ValueError(f'Invalid AWS profile: {name}')
    if not kube['enabled']:
        return
    if not multi:
        if 'contexts' in kube or not kube.get('context') or not kube.get('namespace'):
            raise ValueError('Set context and namespace for single-profile AWS')
        return
    contexts = kube.get('contexts', {})
    if kube.get('default_context') not in contexts:
        raise ValueError('Set a valid default_context')
    for name, context in contexts.items():
        if not name or context.get('aws_profile') not in items or not context.get('namespace'):
            raise ValueError(f'Invalid Kubernetes context: {name}')


def validate_contexts(kube, data):
    if data.get('current-context') != kube['default_context']:
        raise ValueError('Set sandbox-kubeconfig current-context to default_context')
    contexts = {c['name']: c['context'] for c in data.get('contexts') or []}
    users = {u['name']: u['user'] for u in data.get('users') or []}
    for name, target in kube['contexts'].items():
        user = users.get(contexts.get(name, {}).get('user'), {})
        env = user.get('exec', {}).get('env') or []
        if [e['value'] for e in env if e['name'] == 'AWS_PROFILE'] != [target['aws_profile']]:
            raise ValueError(f'Check context, user and exec AWS_PROFILE for {name}')


def load():
    cfg = json.loads((ROOT / 'config.json').read_text())
    tools = json.loads((ROOT / 'tools.json').read_text())
    aws, kube = cfg['aws'], cfg['kubernetes']
    try:
        validate_cloud(aws, kube)
    except (ValueError, TypeError, AttributeError) as error:
        sys.exit(f'Invalid cloud configuration: {error}')
    if aws['enabled'] and not tools['aws']:
        sys.exit('Install AWS CLI and rerun install.sh.')
    if kube['enabled'] and not (tools['kubectl'] and (ROOT / 'sandbox-kubeconfig').is_file()):
        sys.exit('EKS requires kubectl and sandbox-kubeconfig.')
    if kube['enabled'] and 'contexts' in kube and not os.getenv('PI_SAFE_ACTIVE'):
        try:
            data = subprocess.check_output([tools['kubectl'], '--kubeconfig', str(ROOT / 'sandbox-kubeconfig'),
                                            'config', 'view', '-o', 'json'], timeout=10)
            validate_contexts(kube, json.loads(data))
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            sys.exit(f'Invalid sandbox-kubeconfig: {error}')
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
        env['AWS_SHARED_CREDENTIALS_FILE'] = str(root / 'credentials')
        if 'profiles' in aws:
            env.update(AWS_PROFILE=aws['default_profile'], AWS_CONFIG_FILE=str(root / 'aws-config'))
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
    sys.exit(subprocess.call(args + command, env=environment(cfg, ROOT)))
