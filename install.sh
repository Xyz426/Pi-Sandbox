#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec /usr/bin/python3 -I - "$@" <<'PY'
import json, os, shutil, sys, tempfile
from pathlib import Path

if sys.platform != 'darwin' or sys.version_info < (3, 9) or os.getuid() == 0:
    sys.exit('Requires macOS, /usr/bin/python3 >= 3.9 and a non-root user.')
if sys.argv[1:] not in ([], ['--override']):
    sys.exit('Usage: ./install.sh [--override]')
os.umask(0o077)
root = Path.home() / '.config/pi-safe'
bin_dir = Path.home() / '.local/bin'
commands = {'pi-safe': 'launcher.py', 'pi-aws-login': 'refresh.py', 'pi-check': 'check.py',
            'pi-kubeconfig': 'contexts.py'}
marker = root / '.pi-sandbox'
if root.is_symlink() or marker.is_symlink() or (root.exists() and not marker.is_file()):
    sys.exit(f'Refusing to overwrite an unmanaged directory: {root}')
for name, script in commands.items():
    link = bin_dir / name
    if os.path.lexists(link) and not (link.is_symlink() and os.readlink(link) == str(root / script)):
        sys.exit(f'Command already exists: {link}')
shim = root / 'bin'
rc = Path.home() / '.zshrc'
line = 'export PATH="$HOME/.config/pi-safe/bin:$PATH" # Pi-Sandbox --override'
override = '--override' in sys.argv or (root / '.override').is_file()
if override:
    if Path(os.environ.get('ZDOTDIR') or Path.home()).resolve() != Path.home().resolve() or rc.is_symlink():
        sys.exit('Override requires a regular ~/.zshrc and default ZDOTDIR.')
    if shim.is_symlink() or (shim.exists() and not (root / '.override').is_file()):
        sys.exit(f'Unmanaged directory: {shim}')
    for name in ('pi', 'pi-native'):
        if (shim / name).exists() and not (shim / name).is_symlink():
            sys.exit(f'Command already exists: {shim / name}')
# Never rediscover our own wrapper as the native executable.
search = os.pathsep.join(p for p in os.get_exec_path() if Path(p).resolve() != shim.resolve())
tools = {name: shutil.which(name, path=search) for name in ('codex', 'pi', 'aws', 'kubectl')}
if tools['pi'] and Path(tools['pi']).resolve() == (root / 'launcher.py').resolve():
    sys.exit('Recursive Pi wrapper detected. Put native Pi on PATH.')
for name, path in tools.items():
    if (not path and name in ('codex', 'pi')) or (path and not os.path.isabs(path)):
        sys.exit(f'Expected {name} on a trusted absolute PATH')
    print(name, path or '(optional, not found)')
root.mkdir(parents=True, exist_ok=True)
root.chmod(0o700)
bin_dir.mkdir(parents=True, exist_ok=True)
marker.touch()
config = root / 'config.json'
template = Path('config/config.example.json')
if config.is_symlink():
    sys.exit('Expected a regular config.json, not a symlink.')
if not config.exists():
    shutil.copyfile(template, config)
elif not marker.read_text().strip():
    # Older installations used an empty marker and implicit path protections.
    cfg = json.loads(config.read_text())
    sandbox = cfg['sandbox']
    defaults = json.loads(template.read_text())['sandbox']
    for key, paths in [('deny_read', ['~/.aws', '~/.kube', '~/.ssh']),
                       ('extra_read_only', defaults['extra_read_only'])]:
        existing = sandbox.setdefault(key, [])
        if not isinstance(existing, list):
            sys.exit(f'Expected sandbox.{key} to be a list.')
        existing.extend(p for p in paths if p not in existing)
    with tempfile.NamedTemporaryFile(dir=root, mode='w', delete=False) as tmp:
        tmp.write(json.dumps(cfg, indent=2, ensure_ascii=False) + '\n')
    os.replace(tmp.name, config)
    print('Moved built-in path protections to config.json. Review sandbox settings.')
marker.write_text('configured-paths-v1\n')
for script in ['common.py', *commands.values()]:
    dest = root / script
    dest.unlink(missing_ok=True)
    shutil.copyfile(Path('src') / script, dest)
    dest.chmod(0o700)
(root / 'tools.json').write_text(json.dumps(tools, indent=2) + '\n')
for name, script in commands.items():
    link = bin_dir / name
    if not link.is_symlink():
        link.symlink_to(root / script)
if override:
    (root / '.override').touch()
    shim.mkdir(exist_ok=True)
    for name, target in [('pi', root / 'launcher.py'), ('pi-native', tools['pi'])]:
        link = shim / name
        link.unlink(missing_ok=True)
        link.symlink_to(target)
    content = rc.read_text() if rc.exists() else ''
    if line not in content.splitlines():
        with rc.open('a') as f:
            if content and not content.endswith('\n'):
                f.write('\n')
            f.write(line + '\n')
    print('Open a new zsh: pi = sandbox, pi-native = original Pi.')
print(f'Installed in {bin_dir}. Config: {root}/config.json')
if str(bin_dir) not in os.get_exec_path():
    print('Add to your shell profile: export PATH="$HOME/.local/bin:$PATH"')
PY
