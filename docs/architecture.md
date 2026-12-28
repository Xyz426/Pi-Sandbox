# Architecture

```text
Host                                 Codex sandbox
pi-safe -> launcher.py ------------> pi + ordinary children
pi-check -> check.py --------------> local probes / STS / kubectl
pi-aws-login -> refresh.py           !pi-check runs here directly
                 |                       |
       SSO -> AssumeRole -> STS           |
                 |                       |
                 +-> credentials <-------+ read only
```

`common.py` builds the profile and child environment. The installer records absolute tool paths in `tools.json`. The launcher forwards Pi arguments without invoking a shell. `refresh.py` holds one advisory lock and atomically replaces a mode-0600 credentials file after verifying the role. No daemon. [Security boundaries](security.md).
