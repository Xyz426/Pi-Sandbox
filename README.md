# Pi-Sandbox

[简体中文](README.zh-CN.md) · [Configuration](docs/configuration.md) · [Admin setup](docs/admin-setup.md) · [Security](docs/security.md)

Run [Pi](https://github.com/earendil-works/pi) inside the macOS Codex sandbox. Pi keeps your login, sessions, skills and extensions, but by default cannot read `~/.aws`, `~/.kube` or `~/.ssh`. Optionally it gets **read-only** AWS and EKS access through a restricted role, across one or many accounts. No Docker, daemon or pip packages.

## Why Pi-Sandbox?

[Pi](https://github.com/earendil-works/pi) leaves permission prompts and sandboxing to extensions and external tools. After evaluating several options, we chose OpenAI’s [Codex Sandbox](https://developers.openai.com/codex/permissions) rather than maintaining our own macOS sandbox policy. Neither Pi nor Codex needs patching.

## What does Pi-Sandbox add to local sandboxing?

A sandbox can block access to a credential file, but it cannot make an administrator role read-only. **Pi-Sandbox adds optional AWS identity management and EKS permission checks** so agents can work with cloud resources without using your administrator credentials.

| Capability | [Claude Code Bash sandbox](https://code.claude.com/docs/en/sandboxing) | Codex Sandbox | Pi-Sandbox |
| --- | --- | --- | --- |
| Filesystem and network controls | Yes | Yes | Via Codex |
| Block `~/.aws`, `~/.kube` and `~/.ssh` | Configurable | Configurable | By default |
| Verify the AWS account and role, refresh temporary credentials | — | — | `pi-aws-login` |
| Check the EKS context and Kubernetes permissions | — | — | `pi-check` and optional startup checks |

This comparison covers local CLI sandboxes only. A dash means the sandbox itself does not manage this task; external tools and enterprise integrations are outside the comparison.

## How it works

```text
Host terminal                                          Sandbox (Pi)
~/.aws/config  ─ pi-aws-login ─ verify role ─→ credentials ────→ aws --profile <account>
~/.kube/config ─ pi-kubeconfig ──────────────→ sandbox-kubeconfig → kubectl --context <cluster>
config.json    ─ pi / pi-safe ─ startup checks ────────────────→ Pi
```

## 1. Install

Needs macOS, Xcode Command Line Tools (`xcode-select --install`), Pi with a working model login and a current [Codex CLI](https://developers.openai.com/codex/cli/). For cloud access also [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) and [kubectl](https://kubernetes.io/docs/tasks/tools/install-kubectl-macos/). Run in a normal terminal, not inside Pi:

```sh
git clone https://github.com/Xyz426/Pi-Sandbox.git
cd Pi-Sandbox
./install.sh --override   # or ./install.sh to keep `pi` unchanged and use `pi-safe`
```

Open a new terminal. With `--override`, `pi` runs sandboxed and `pi-native` runs the original Pi. Without it, use `pi-safe`. If the command is not found, add `export PATH="$HOME/.local/bin:$PATH"` to `~/.zshrc`.

**Local development only?** You're done: `cd` into a project (not your home directory) and run `pi`.

**File access:** review `sandbox.deny_read` and `sandbox.extra_read_only` in `~/.config/pi-safe/config.json`. Removing a path can expose credentials or allow changes to Pi itself. To block Docker, GitHub, Google Cloud or Azure credentials, add `~/.docker/config.json`, `~/.config/gh`, `~/.config/gcloud` or `~/.azure` to `deny_read` as needed. Restart Pi after edits.

## 2. Connect AWS and EKS (optional)

You need a restricted role (for example `AI-Agent-ReadOnly`) in each AWS account, and an EKS access entry for it on each cluster. If nobody has created them yet, see [Admin setup](docs/admin-setup.md). Never use an administrator role for Pi.

**a. Add one agent profile per account** to `~/.aws/config`, next to your existing SSO profile:

```ini
[profile ai-agent-dev]
source_profile = company-dev          # your existing SSO profile for that account
role_arn = arn:aws:iam::111111111111:role/AI-Agent-ReadOnly
role_session_name = pi-agent
duration_seconds = 1800
```

**b. Make sure each cluster has a context** in `~/.kube/config` (any profile works, admin included; its identity is not copied):

```sh
aws eks update-kubeconfig --profile company-dev --region us-east-1 --name dev-eks --alias DEV-EKS
```

**c. List accounts and clusters**: in `~/.config/pi-safe/config.json`, replace the `aws` and `kubernetes` sections. Start from the [example](config/config.multi-account.example.json); one account is simply a list with one entry:

```json
"aws": {
  "enabled": true,
  "accounts": [
    {"name": "dev", "sso_profile": "company-dev", "agent_profile": "ai-agent-dev",
     "account_id": "111111111111", "role_name": "AI-Agent-ReadOnly", "region": "us-east-1"}
  ]
},
"kubernetes": {
  "enabled": true,
  "clusters": [{"context": "DEV-EKS", "account": "dev", "namespace": "default"}]
}
```

`name` is what Pi uses with `--profile`. `context` is the name from step b. `account` says which role that cluster uses.

**d. Generate the sandbox kubeconfig** (rerun whenever you change `clusters`):

```sh
pi-kubeconfig
```

It copies each listed context and swaps only its identity for the agent role.

## 3. Daily use

1. Terminal A: `pi-aws-login`. It opens the browser only if your SSO session has expired. Leave it running; it verifies and refreshes every account, and stops after `session_hours` (default 4). Ctrl+C stops it early. Either way it removes the credentials.
2. Terminal B, in a project: `pi`.

Inside Pi, always name the target: `aws --profile dev s3 ls`, `kubectl --context DEV-EKS get pods`. There is no default, so a command never reaches an account by accident.

Run `pi-check` (or `!pi-check` inside Pi) to see what works:

```text
AWS dev: AI-Agent-ReadOnly (identity only)
Context DEV-EKS, namespace: default
  delete pods: DENY
  ...
Context PROD-EKS: SKIPPED (Unauthorized: no EKS access entry for this role)
```

`SKIPPED` means a path was missing or a cloud check did not run. It does not confirm access was denied. With `"preflight": "enforce"` in `config.json`, Pi refuses to start if an identity is wrong or a role could delete or modify workloads. Details in [Configuration](docs/configuration.md#startup-checks).

## Update, uninstall, help

- **Update:** stop Pi and `pi-aws-login`, then `git pull --ff-only && ./install.sh`. The first upgrade from built-in path rules adds those protections to your existing lists once. Later updates respect removals.
- **Uninstall:** `./uninstall.sh`. Configuration and kubeconfig stay in `~/.config/pi-safe`.
- **Account skipped by `pi-aws-login`:** the line shows the AWS CLI error. Common causes: the agent profile is missing, the role does not trust your SSO role, or a cached session expired after the role was recreated.
- **Orca selection or `Cmd+C` fails:** try `pi-safe --tui-mode regular`. To keep it, set `"tuiMode": "regular"` in `~/.pi/agent/settings.json` and restart Pi. This affects both native Pi and Pi-Sandbox.
- **`/copy` reports `Clipboard unavailable`:** set `pi.clipboard_osc52` to `true` in `~/.config/pi-safe/config.json` and allow OSC 52 writes in a trusted terminal.
- **Git worktree `index.lock` denied?** See [workspace inheritance](docs/configuration.md#workspace-inheritance). Disabling it relaxes more than Git protections.
- **More:** [Troubleshooting](docs/troubleshooting.md) · [Configuration reference](docs/configuration.md) · [Architecture](docs/architecture.md)
- **Tests:** `/usr/bin/python3 -m unittest discover -s tests -v` (macOS with Pi and Codex; no AWS login needed).

## Security limits

For trusted projects. Writes are limited to the workspace, but **other projects can still be read**. Pi has network access and shares your Pi login and history. Anything in the sandbox can copy the published read-only credentials. Only IAM, EKS and RBAC enforce cloud permissions. [Details](docs/security.md) · [MIT](LICENSE)
