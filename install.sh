#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec /usr/bin/python3 -I - <<'PY'
import json, os, shutil, sys
from pathlib import Path

if sys.platform != 'darwin' or sys.version_info < (3, 9) or os.getuid() == 0:
    sys.exit('Requires macOS, /usr/bin/python3 >= 3.9 and a non-root user.')
os.umask(0o077)
root = Path.home() / '.config/pi-safe'
bin_dir = Path.home() / '.local/bin'
commands = {'pi-safe': 'launcher.py', 'pi-aws-login': 'refresh.py', 'pi-check': 'check.py'}
marker = root / '.pi-sandbox'
if root.is_symlink() or (root.exists() and not marker.is_file()):
    sys.exit(f'Refusing to overwrite an unmanaged directory: {root}')
for name, script in commands.items():
    link = bin_dir / name
    if os.path.lexists(link) and not (link.is_symlink() and os.readlink(link) == str(root / script)):
        sys.exit(f'Command already exists: {link}')
tools = {name: shutil.which(name) for name in ('codex', 'pi', 'aws', 'kubectl')}
for name, path in tools.items():
    if (not path and name in ('codex', 'pi')) or (path and not os.path.isabs(path)):
        sys.exit(f'Expected {name} on a trusted absolute PATH')
    print(name, path or '(optional, not found)')
root.mkdir(parents=True, exist_ok=True)
root.chmod(0o700)
bin_dir.mkdir(parents=True, exist_ok=True)
marker.touch()
for script in ['common.py', *commands.values()]:
    dest = root / script
    dest.unlink(missing_ok=True)
    shutil.copyfile(Path('src') / script, dest)
    dest.chmod(0o700)
if not (root / 'config.json').exists():
    shutil.copyfile('config/config.example.json', root / 'config.json')
(root / 'tools.json').write_text(json.dumps(tools, indent=2) + '\n')
for name, script in commands.items():
    link = bin_dir / name
    if not link.is_symlink():
        link.symlink_to(root / script)
print(f'Installed in {bin_dir}. Config: {root}/config.json')
if str(bin_dir) not in os.get_exec_path():
    print('Add to your shell profile: export PATH="$HOME/.local/bin:$PATH"')
PY
