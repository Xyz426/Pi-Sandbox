# Migration / 旧版迁移

The installer rejects unmanaged directories and conflicting links. Never force replacement. Stop `pi-aws-login` and Pi first. Confirm the old commands are your own symlinks and inspect their targets. Keep a private backup outside the repo. Do not migrate credentials, locks or old scripts.

手工安装版：先退出全部会话，检查 `ls -l ~/.local/bin/pi-safe ~/.local/bin/pi-aws-login`。仅当它们是原来的软链接时，将旧目录和链接移到一个新的私有备份目录，再安装。不要用 `sudo`。

```sh
backup=$(mktemp -d "$HOME/.config/pi-safe-backup.XXXXXX") &&
  mv ~/.config/pi-safe "$backup/" &&
  mv ~/.local/bin/pi-safe ~/.local/bin/pi-aws-login "$backup/"
```

Check for residual AWS credentials and remove them from the backup. After installation, configure AWS manually and migrate only a reviewed agent kubeconfig. Delete the backup after verification. Avoid running Pi with unprotected backups in the home directory.

## Common issues

- `command not found`: check PATH and `~/.config/pi-safe/tools.json`. Reinstall after changing Node versions or adding tools.
- `-P` or profile parsing error: update Codex CLI. No unsandboxed fallback.
- `Clipboard unavailable`: set `pi.clipboard_osc52` to `true` if your terminal permits it. In iTerm2, keep clipboard reads on Ask Each Time. Terminal writes can replace your clipboard. Alternatively use `pi-safe --tui-mode regular`.
- OAuth write failures: check for custom read-only rules affecting `~/.pi/agent` and lock directories. Do not share `auth.json`.
- `UNKNOWN` on a directory: missing and inaccessible are different. Network disabled, absent AWS login or inaccessible cluster also prevent cloud checks.
- A leftover `refresh.lock` is normal. Never delete it while the helper is running.
