# Troubleshooting / 常见问题

## Installation directory already exists / 安装目录已存在

The installer won't overwrite an unmanaged `~/.config/pi-safe` directory. Check its contents and move it aside before retrying.

安装器不会覆盖不由它管理的 `~/.config/pi-safe` 目录。请确认目录内容，移至安全位置后再安装。

## Common issues

- `command not found`: check PATH and `~/.config/pi-safe/tools.json`. Reinstall after changing Node versions or adding tools.
- `-P` or profile parsing error: update Codex CLI. No unsandboxed fallback.
- `Clipboard unavailable`: set `pi.clipboard_osc52` to `true` if your terminal permits it. In iTerm2, keep clipboard reads on Ask Each Time. Terminal writes can replace your clipboard. Alternatively use `pi-safe --tui-mode regular`.
- OAuth write failures: check for custom read-only rules affecting `~/.pi/agent` and lock directories. Do not share `auth.json`.
- `UNKNOWN` on a directory: missing and inaccessible are different. Network disabled, absent AWS login or inaccessible cluster also prevent cloud checks.
- A leftover `refresh.lock` is normal. Never delete it while the helper is running.
