# Configuration reference / 配置参考

All settings live in `~/.config/pi-safe/config.json` (created by `./install.sh`). Restart Pi after editing. Never put secrets in it. Examples: [local only](../config/config.example.json) · [AWS + EKS](../config/config.multi-account.example.json).

## Fields

| Field | Meaning |
| --- | --- |
| `preflight` | `off` (default), `warn` or `enforce`; see [startup checks](#startup-checks). Top level, next to `pi`. |
| `pi.model` | `null` keeps Pi's default model; a value is passed as `--model` unless you pass one. |
| `pi.clipboard_osc52` | `true` lets Pi ask the terminal to write the clipboard. Use only in a trusted terminal. |
| `sandbox.inherit_codex_workspace` | Inherit Codex `:workspace`. Default `true`. See [workspace inheritance](#workspace-inheritance). |
| `sandbox.network_access` | Network for models and cloud APIs. Default `true`. |
| `sandbox.deny_read` | Files and directories to block. An empty list disables these rules and their checks. |
| `sandbox.extra_read_only` | Paths to protect against writes, including files inside writable directories. |
| `sandbox.extra_writable` | Extra writable paths. Keep narrow; cannot overlap a denied or read-only built-in. |
| `aws.enabled` | Turn AWS on. |
| `aws.session_hours`, `aws.refresh_minutes` | How long `pi-aws-login` keeps refreshing before it exits and removes the credentials, and the longest wait between refreshes. Not the STS lifetime (`duration_seconds` in `~/.aws/config`). |
| `aws.accounts[]` | One entry per account (below). |
| `kubernetes.enabled` | Turn EKS on; requires AWS. |
| `kubernetes.clusters[]` | One entry per cluster (below). |

Account entry:

| Key | Meaning |
| --- | --- |
| `name` | Profile name inside the sandbox (`aws --profile <name>`). Letters, digits, `_`, `-`; unique; not `default`. |
| `sso_profile` | Host SSO profile used to log in. Profiles sharing an `sso-session` need one browser login, skipped while the SSO session is still valid. |
| `agent_profile` | Host profile that assumes the restricted role. |
| `account_id` | 12-digit account, as a string. Checked against STS. |
| `role_name` | Role name (not ARN). Checked against STS and `kubectl auth whoami`. |
| `region` | Default region for this profile inside the sandbox. |

Cluster entry:

| Key | Meaning |
| --- | --- |
| `context` | Context name in your host `~/.kube/config`; Pi uses the same name. |
| `account` | `name` of the account whose role this cluster uses. |
| `namespace` | Namespace the startup checks probe. Grants nothing. |

## Startup checks

With `preflight` set to `warn` or `enforce`, every start of `pi`/`pi-safe` (including `--continue` and `--version`) first runs these checks inside the sandbox. `pi-check` runs the same checks on demand.

1. Each `deny_read` entry is probed by opening the directory or file without reading its contents. Missing paths are `SKIPPED`, not proof of denial. `ALLOW` or `UNKNOWN` fails the check.
2. For each account published by `pi-aws-login`: STS must return that account and role. This checks identity, **not** AWS permissions.
3. For each cluster of a verified account, using one token per cluster: `kubectl auth whoami` must return that account's role; deleting Pods, Deployments and Services and patching or updating Deployments must be denied. Reads, including Secrets, are not probed; restrict them with RBAC.

| Result | `warn` | `enforce` |
| --- | --- | --- |
| All pass, or `SKIPPED` (not logged in, account not published, cluster `Unauthorized`) | start | start |
| Wrong identity, `UNKNOWN`, or a modify/delete permission allowed | warn, start | refuse |

If `pi-aws-login` is not running at startup, cloud checks are skipped. Checks are a snapshot; a later login or policy change is only seen by the next start or `!pi-check`.

## Workspace inheritance

Keep `inherit_codex_workspace` enabled unless you need a custom profile. If Git cannot create `index.lock` in a linked worktree, merge these fields into `sandbox` and restart Pi:

```json
{
  "inherit_codex_workspace": false,
  "extra_writable": ["~/repos", "~/orca/workspaces"]
}
```

Replace both paths with the **parent folders** of your main repositories and worktrees. Do not also list the individual worktree: Codex may protect its Git metadata again. Setting `false` alone does not guarantee Git writes.

**Not a Git-only switch.** The custom profile allows broad reads, writes to the launch directory and temporary directories, and keeps Pi-Sandbox's explicit rules below. It does not inherit Codex's `:workspace` safeguards. All sessions can modify files in the listed folders, including other projects, Git hooks and configuration. Use only trusted, narrow folders.

## Sandbox permissions

The [default template](../config/config.example.json) lists the editable path rules. On the first upgrade from the old built-in rules, the installer adds only the former implicit protections to existing lists. It preserves custom entries, including optional CLI credential paths. Later installs do not restore removed entries.

| Path | Access |
| --- | --- |
| Current workspace | Read/write, subject to the selected profile |
| `~/.config/pi-safe` | Built-in read-only protection |
| `~/.pi/agent` | Writable for sessions, OAuth and locks |
| `~/.aws`, `~/.kube`, `~/.ssh`, `~/.netrc`, shell history and `~/.codex/auth.json` | Denied by default via `deny_read` |
| `~/.local/bin` and Pi's `bin/`, `extensions/`, `git/`, `install/`, `skills/`, `settings.json` | Read-only by default via `extra_read_only` |

Inside the sandbox only `HOME`, `PATH` and `TERM` are inherited from your shell, plus the AWS/kubeconfig variables Pi-Sandbox sets. Pi must not start from `/`, your home directory, `~/.config`, `~/.local` or a protected directory.

## Older single-account format

Configurations written before multi-account support still work unchanged:

```json
"aws": {"enabled": true, "sso_profile": "company-sso", "agent_profile": "ai-agent-readonly",
        "account_id": "111111111111", "role_name": "AI-Agent-ReadOnly", "region": "us-east-1",
        "session_hours": 4, "refresh_minutes": 8},
"kubernetes": {"enabled": true, "context": "agent", "namespace": "default"}
```

Here credentials are the sandbox's default profile, so `aws` works without `--profile`, and `pi-kubeconfig` sets `current-context`, so `kubectl` works without `--context`. Full example: [config.aws-eks.example.json](../config/config.aws-eks.example.json). To move to the list form, wrap the account fields in `accounts: [{"name": "...", ...}]` and the cluster in `clusters: [{"context": "...", "account": "...", "namespace": "..."}]`, then rerun `pi-kubeconfig`.
