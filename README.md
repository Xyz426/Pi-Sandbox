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

## Update or remove

Stop all Pi-Sandbox sessions first. From a trusted checkout, run `git pull --ff-only && ./install.sh` to update scripts and rediscover tools. Existing configuration is retained. `./uninstall.sh` removes commands, scripts and published credentials; it keeps user configuration, kubeconfig and installation marker. Never commit your runtime directory.

Run the offline suite with `/usr/bin/python3 -m unittest discover -s tests -v` on macOS with Pi and Codex on PATH. Tests do not require AWS credentials.
