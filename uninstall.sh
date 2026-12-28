#!/bin/sh
set -eu
root="$HOME/.config/pi-safe"
[ -f "$root/.pi-sandbox" ] && [ ! -L "$root" ] || exit 1
if [ -f "$root/.override" ]; then
    /usr/bin/python3 -I - <<'PY'
from pathlib import Path
rc = Path.home() / '.zshrc'
line = b'export PATH="$HOME/.config/pi-safe/bin:$PATH" # Pi-Sandbox --override'
if rc.is_file() and not rc.is_symlink():
    data = rc.read_bytes()
    clean = b''.join(s for s in data.splitlines(True) if s.rstrip(b'\r\n') != line)
    if clean != data:
        rc.write_bytes(clean)
PY
    [ ! -L "$root/bin" ] || exit 1
    for name in pi pi-native; do
        if [ -L "$root/bin/$name" ]; then rm "$root/bin/$name"; fi
    done
    rmdir "$root/bin" 2>/dev/null || true
    rm "$root/.override"
    echo 'Open a new zsh to reset PATH.'
fi
for pair in pi-safe:launcher pi-aws-login:refresh pi-check:check pi-kubeconfig:contexts; do
    link="$HOME/.local/bin/${pair%:*}"
    if [ "$(readlink "$link" || true)" = "$root/${pair#*:}.py" ]; then rm "$link"; fi
done
for file in launcher.py refresh.py check.py contexts.py common.py tools.json credentials aws-config; do
    rm -f "$root/$file"
done
echo "User configuration retained in $root"
