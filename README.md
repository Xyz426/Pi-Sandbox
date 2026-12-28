# Pi-Sandbox

[简体中文](README.zh-CN.md) · [Security](docs/security.md) · [Architecture](docs/architecture.md)

Run [Pi](https://github.com/earendil-works/pi) and its child processes inside the macOS Codex sandbox. No Docker, extra model calls, or background service. AWS and EKS are optional.

**Trust model:** for trusted projects. `:workspace` restricts writes, not reads of all other projects. Network access and shared Pi sessions, OAuth and extensions are on by default. This is not a VM or a guarantee of read-only cloud access.

## Quick start

Requires macOS with `/usr/bin/python3` ≥ 3.9 (Xcode Command Line Tools), a working Pi login and a current [Codex CLI](https://developers.openai.com/codex/cli/) with `codex sandbox -P` support. Install these first. No sudo or pip. [Migrating a manual install?](docs/troubleshooting.md)

```sh
git clone https://github.com/Xyz426/Pi-Sandbox.git
cd Pi-Sandbox
./install.sh
export PATH="$HOME/.local/bin:$PATH"
pi-safe --version
pi-check
```

Persist the PATH export in your shell profile if needed. **Change to the project you want to edit** before launching `pi-safe` or `pi-safe --continue`. Don't run from your home directory. All Pi arguments are forwarded.

| Command | Where | Purpose |
| --- | --- | --- |
| `pi-safe` | Project terminal | Start Pi without requiring AWS login |
| `pi-check` | Project terminal or `!pi-check` in Pi | Probe directory listing and optional cloud permissions |
| `pi-aws-login` | Separate host terminal | Optional foreground SSO refresh; Ctrl+C stops it |

## Make `pi` the default sandbox (optional, zsh)

Run `./install.sh --override` instead of `./install.sh`, then open a new zsh and check `type -a pi`. The first match should be `~/.config/pi-safe/bin/pi`. `pi --continue` now runs sandboxed; `pi-native` explicitly runs the original Pi **without** the sandbox.

This appends one tagged PATH line to a regular `~/.zshrc` and leaves native Pi untouched. Remove conflicting aliases/functions first. Updates preserve override mode. To revert, stop sessions, run `./uninstall.sh && ./install.sh` and open a new shell. Apps that don't inherit this PATH or use absolute paths must call `pi-safe` explicitly.

## Configuration

Edit `~/.config/pi-safe/config.json`, not the [template](config/config.example.json). Restart Pi after changes. `model: null` uses Pi's default. OSC 52 is opt-in. Additional filesystem paths must be absolute or start with `~/`. Keep writable exceptions minimal. The built-in deny rules cover `~/.aws`, `~/.kube` and `~/.ssh`.

- [AWS SSO and restricted role](docs/aws-setup.md)
- [EKS and authorization checks](docs/eks-setup.md)
- [Migration & troubleshooting](docs/troubleshooting.md)

## AWS: create a dedicated agent role first (optional)

**`AI-Agent-ReadOnly` is an example IAM role you or your administrator create, not an AWS default.** The installer provisions no cloud resources. Leave AWS disabled for local development.

```text
Host SSO profile (company-sso) → sts:AssumeRole → AI-Agent-ReadOnly
                                              → temporary credentials for sandboxed tools
```

1. In the target account, open **IAM → Roles → Create role → Custom trust policy**. Trust only the approved SSO source role. Confirm the source can call `sts:AssumeRole` on the target. No additional SSO user or long-lived key is required.
2. Attach a reviewed least-privilege policy. The prototype used AWS-managed [AIDevOpsAgentAccessPolicy](https://docs.aws.amazon.com/aws-managed-policy/latest/reference/AIDevOpsAgentAccessPolicy.html). It permits writes including `support:CreateCase` and **is not strictly read-only**. Use a custom policy for strict read-only access.
3. Follow the [trust policy, profile and config examples](docs/aws-setup.md). `sso_profile` identifies the host login; `agent_profile` assumes the restricted role. Never substitute the source for the agent profile.
4. Run `pi-aws-login` on the host and `pi-check` from a project terminal. Verify the account and role. [Authorize that role separately for EKS](docs/eks-setup.md) if needed.

## Startup permission checks

Set `"preflight": "enforce"` at the **top level** of `~/.config/pi-safe/config.json`, alongside `pi` and `sandbox`. Upgrades preserve existing settings; a missing key means `off`.

| Mode | `pi-safe` or the `pi` override |
| --- | --- |
| `off` (default) | No startup probes. `!pi-check` remains available. |
| `warn` | Report failures to stderr, then start Pi. |
| `enforce` | Exit before starting Pi on any mismatch or `UNKNOWN`. |

When enabled, every invocation (even `--continue` and `--version`) checks inside the same sandbox before executing Pi. Invalid configuration or a sandbox error never triggers a native fallback. `pi-native` bypasses this launcher.

- Listing `~/.aws`, `~/.kube` and `~/.ssh` must be denied. Missing directories are `UNKNOWN`.
- AWS: STS must match the configured account and assumed role. This **does not check AWS delete permissions**. A failed identity check stops further cloud probes.
- Kubernetes: require the configured context. Parallel `kubectl auth can-i` calls in the configured namespace must allow Pod and log reads; deny deleting Pods, Deployments and Services, patching/updating Deployments, getting/listing Secrets and creating Pod exec sessions. No deletions are attempted.
- Disabled integrations are skipped. If the dedicated credentials file is absent at startup, both cloud checks are skipped and local work is allowed if local probes pass. An existing but unusable file is not skipped.

**Snapshot, not continuous enforcement.** For full coverage, run `pi-aws-login` in a separate terminal before starting Pi. If you log in later or permissions change, rerun `!pi-check`. Manual checks never stop an existing session. IAM and Kubernetes authorization remain the actual controls.

## Update or remove

Stop all Pi-Sandbox sessions first. From a trusted checkout, run `git pull --ff-only && ./install.sh` to update scripts and rediscover tools. Existing configuration is retained. `./uninstall.sh` removes commands, scripts and published credentials; it keeps user configuration, kubeconfig and installation marker. Never commit your runtime directory.

Run the offline suite with `/usr/bin/python3 -m unittest discover -s tests -v` on macOS with Pi and Codex on PATH. Tests do not require AWS credentials.
