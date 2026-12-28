# Architecture

```text
Host                                     Codex sandbox
pi / pi-safe -> launcher.py ---------->  check.py (preflight) -> pi + ordinary children
pi-check -> check.py ----------------->  local probes / STS per account / kubectl per context
pi-aws-login -> refresh.py               !pi-check runs here directly
   SSO login (once per sso-session)          |
   AssumeRole + STS verify per account       |
   -> credentials [one section/account] <----+ read only
pi-kubeconfig -> contexts.py
   host ~/.kube/config contexts -> sandbox-kubeconfig (exec: aws eks get-token, AWS_PROFILE=<account>)
```

`common.py` loads and validates `config.json`, builds the Codex profile and the child environment, and writes `aws-config` (per-profile regions) before each sandbox start. The installer records absolute tool paths in `tools.json`. The launcher forwards Pi arguments without invoking a shell. `refresh.py` holds one advisory lock and atomically replaces a mode-0600 credentials file with every account it could verify. `contexts.py` keeps server and CA from the host contexts and replaces only the token identity. No daemon. [Security boundaries](security.md).
