# Troubleshooting / 常见问题

## Installation directory already exists / 安装目录已存在

The installer won't overwrite an unmanaged `~/.config/pi-safe` directory. Check its contents and move it aside before retrying.

安装器不会覆盖不由它管理的 `~/.config/pi-safe` 目录。请确认目录内容，移至安全位置后再安装。

## AWS and EKS

- `Skipped <account>: … InvalidClientTokenId`: AWS CLI reused a cached session for a role that was since recreated. Wait for it to expire, or remove the matching file in `~/.aws/cli/cache`, then restart `pi-aws-login`.
- `Skipped <account>: … AccessDenied … AssumeRole`: the role's trust policy does not allow your SSO role. See [Admin setup](admin-setup.md).
- `Skipped <account>: … profile … could not be found`: add the agent profile to `~/.aws/config`.
- `Context X: SKIPPED (Unauthorized …)`: the role has no access entry on that cluster, or the entry predates a role recreation. See [Admin setup](admin-setup.md#note-recreating-the-role--角色重建).
- `Context X: identity … (expected …)`: the context authenticates as a different role; rerun `pi-kubeconfig` and check `account` in `config.json`.
- `pi-kubeconfig` skipped a context: it must exist in `~/.kube/config` and use `aws eks get-token` without `--role-arn`.
- Inside Pi, `kubectl` says no current context or `aws` finds no credentials: name the target with `--context` / `--profile` (multi-account form has no default).

## Common issues

- `command not found`: check PATH and `~/.config/pi-safe/tools.json`. Reinstall after changing Node versions or adding tools.
- `-P` or profile parsing error: update Codex CLI. No unsandboxed fallback.
- **Mouse selection or `Cmd+C` fails in Orca:** try `pi-safe --tui-mode regular`. To make it permanent, add or update `"tuiMode": "regular"` in `~/.pi/agent/settings.json` without replacing other settings. Restart Pi. Native Pi and Pi-Sandbox share this setting.
- **Pi `/copy` reports `Clipboard unavailable`:** set `pi.clipboard_osc52` to `true` in `~/.config/pi-safe/config.json` and restart Pi-Sandbox. Your terminal must support and allow OSC 52 writes. These can replace your clipboard. In iTerm2, keep clipboard reads on Ask Each Time.
- OAuth write failures: check for custom read-only rules affecting `~/.pi/agent` and lock directories. Do not share `auth.json`.
- `SKIPPED` on a `deny_read` path: the path was not found. No need to create it. `UNKNOWN` means the probe failed for another reason; check the path before using `enforce`.
- A leftover `refresh.lock` is normal. Never delete it while the helper is running.
