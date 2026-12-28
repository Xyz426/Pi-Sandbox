#!/bin/sh
set -eu
root="$HOME/.config/pi-safe"
[ -f "$root/.pi-sandbox" ] && [ ! -L "$root" ] || exit 1
for pair in pi-safe:launcher pi-aws-login:refresh pi-check:check; do
    link="$HOME/.local/bin/${pair%:*}"
    if [ "$(readlink "$link" || true)" = "$root/${pair#*:}.py" ]; then rm "$link"; fi
done
for file in launcher.py refresh.py check.py common.py tools.json credentials; do
    rm -f "$root/$file"
done
echo "User configuration retained in $root"
