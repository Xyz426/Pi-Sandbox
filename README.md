# Pi-Sandbox

[简体中文](README.zh-CN.md) · [Architecture](docs/architecture.md) · [Security](docs/security.md)

Run Pi and its ordinary child processes inside the macOS Codex sandbox. Keep your Pi login, sessions, skills and extensions. No Docker, additional model calls, daemon or pip packages.

**Choose a path:** Local development: §§1–2 only. AWS: add §§3, 5–6. AWS + EKS: follow §§1–6. Several accounts or clusters: §§1, 3, 4.1, then §7. Skip provisioning if an administrator already set it up.

```text
Host: ~/.aws/config → pi-aws-login → STS role check → temporary credentials
                                                         ↓ read-only
~/.config/pi-safe/config.json → pi-safe → Codex sandbox → Pi → aws
                                       sandbox-kubeconfig → kubectl → aws eks get-token
```

## 1. Install on macOS

Use a trusted terminal, not Pi. Install Xcode Command Line Tools (`xcode-select --install` if needed), [Pi](https://github.com/earendil-works/pi) with a working model login and [Codex CLI](https://developers.openai.com/codex/cli/). Check `/usr/bin/python3` ≥ 3.9 and `codex sandbox --help` for `-P`. For cloud use, also install [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) and, for EKS, [kubectl](https://kubernetes.io/docs/tasks/tools/install-kubectl-macos/). Reinstall after adding or moving tools.

```sh
git clone https://github.com/Xyz426/Pi-Sandbox.git
cd Pi-Sandbox
./install.sh
export PATH="$HOME/.local/bin:$PATH"
pi-safe --version
```

Persist the PATH export if needed. No sudo. The installer copies scripts, saves absolute tool paths in `~/.config/pi-safe/tools.json` and creates `config.json` from the [local defaults](config/config.example.json). It does not create cloud resources.

**Optional zsh override:** use `./install.sh --override` instead. It adds one tagged PATH line to a regular `~/.zshrc`. Open a new zsh; `type -a pi` should list `~/.config/pi-safe/bin/pi` first. Remove conflicting aliases or functions. `pi` now means `pi-safe`; `pi-native` explicitly runs **outside** the sandbox. IDEs using absolute paths or a different PATH must call `pi-safe` directly.

## 2. Local development

Change to the project you want to edit, not your home directory. Run `pi-safe` or `pi-safe --continue`. Pi arguments are forwarded. Use `pi-check` in a project terminal or `!pi-check` inside Pi. **No AWS account? You're done.**

## 3. AWS: create a dedicated IAM role and two profiles

`AI-Agent-ReadOnly` is an example role **you or your administrator create**, not an AWS default. No new SSO user or long-lived key is required. All values below are placeholders. The example uses one account. For cross-account access, use the source account in the SSO profile and trust policy, the target account for the agent role and EKS.

### 3.1 Host SSO and trust

Reuse an approved source profile or run `aws configure sso --profile company-sso`. Obtain the start URL, SSO region, account and permission set from your organization. The Identity Center region may differ from the workload region.

In the **target** account open **IAM → Roles → Create role → Custom trust policy**. Copy the source role's full **IAM ARN including path** from IAM Roles, not the temporary `arn:aws:sts::…` session ARN. Replace both source account references and the exact role path below. Never omit the condition. Other authorized users of the same source role may also assume the target.

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"AWS": "arn:aws:iam::123456789012:root"},
    "Action": "sts:AssumeRole",
    "Condition": {
      "ArnEquals": {
        "aws:PrincipalArn": "arn:aws:iam::123456789012:role/aws-reserved/sso.amazonaws.com/eu-west-1/AWSReservedSSO_Example_0123456789abcdef"
      }
    }
  }]
}
```

Confirm the source has `sts:AssumeRole` on the target role. Name the target `AI-Agent-ReadOnly`. Trust controls **who can assume it**. Its permissions control **what it can do**. For an identity-only test no service policy is needed. For this EKS example, attach a narrow policy allowing cluster description:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": "eks:DescribeCluster",
    "Resource": "arn:aws:eks:us-east-1:123456789012:cluster/example-eks"
  }]
}
```

The prototype used AWS-managed [AIDevOpsAgentAccessPolicy](https://docs.aws.amazon.com/aws-managed-policy/latest/reference/AIDevOpsAgentAccessPolicy.html). It permits writes such as `support:CreateCase`, is **not strictly read-only**, and is not required. Review effective permissions before adding services. [AWS setup notes](docs/aws-setup.md)

### 3.2 File 1: `~/.aws/config` (host only)

Merge these sections; do not replace other profiles or duplicate the SSO sections created by the wizard. `company-sso` authenticates the human. `ai-agent-readonly` assumes the target role. Never substitute the source for the agent profile.

```ini
[sso-session company]
sso_start_url = https://example.awsapps.com/start
sso_region = eu-west-1
sso_registration_scopes = sso:account:access

[profile company-sso]
sso_session = company
sso_account_id = 123456789012
sso_role_name = Example
region = us-east-1

[profile ai-agent-readonly]
source_profile = company-sso
role_arn = arn:aws:iam::123456789012:role/AI-Agent-ReadOnly
role_session_name = pi-agent
duration_seconds = 1800
region = us-east-1
```

```sh
aws sso login --profile company-sso
aws sts get-caller-identity --profile ai-agent-readonly --query Arn --output text
```

Expect `arn:aws:sts::123456789012:assumed-role/AI-Agent-ReadOnly/pi-agent` with your target account. Stop on mismatch. Only commercial `arn:aws` roles are supported. AWS only? Skip to §5.

## 4. EKS: authorize the role and generate a kubeconfig

### 4.1 Cluster access

Use an approved provisioning profile in the target account (shown as `company-sso`). Check the account, cluster and existing grants first:

```sh
aws sts get-caller-identity --profile company-sso --query Account --output text
aws eks list-clusters --profile company-sso --region us-east-1
aws eks describe-cluster --profile company-sso --region us-east-1 --name example-eks --query cluster.accessConfig.authenticationMode
aws eks list-access-entries --profile company-sso --region us-east-1 --cluster-name example-eks
```

**The next two commands change cloud permissions.** Only an authorized administrator should run them. Require `API` or `API_AND_CONFIG_MAP`; for `CONFIG_MAP` stop and consult the cluster owner. Skip creation if the entry exists. Review existing policies and RBAC: reassociation can change scope; other grants may allow more. Use the target IAM role ARN, not a session ARN.

```sh
role=arn:aws:iam::123456789012:role/AI-Agent-ReadOnly
aws eks create-access-entry --profile company-sso --region us-east-1 \
  --cluster-name example-eks --principal-arn "$role" --type STANDARD
```

Grant view access to just the required namespace:

```sh
role=arn:aws:iam::123456789012:role/AI-Agent-ReadOnly
aws eks associate-access-policy --profile company-sso --region us-east-1 \
  --cluster-name example-eks --principal-arn "$role" \
  --policy-arn arn:aws:eks::aws:cluster-access-policy/AmazonEKSViewPolicy \
  --access-scope type=namespace,namespaces=default
```

### 4.2 File 2: `~/.config/pi-safe/sandbox-kubeconfig`

Generate a **new** file in a host terminal. Every command targets the dedicated file, not `~/.kube/config`. The trailing `-` removes `AWS_PROFILE` so the token command uses the agent credentials instead of a host profile.

```sh
(
  set -e
  umask 077
  file="$HOME/.config/pi-safe/sandbox-kubeconfig"
  if [ -e "$file" ] || [ -L "$file" ]; then echo 'File exists; review it first.'; exit 1; fi
  aws eks update-kubeconfig --profile ai-agent-readonly --region us-east-1 \
    --name example-eks --alias agent --user-alias agent --kubeconfig "$file"
  kubectl --kubeconfig "$file" config set-credentials agent --exec-env=AWS_PROFILE-
  kubectl --kubeconfig "$file" config set-context agent --namespace=default
  kubectl --kubeconfig "$file" config current-context
)
```

Expect `agent`. Edit only `command: aws` to use the trusted absolute path reported by `command -v aws`. Keep the generated server, CA and arguments. **Illustration only; do not paste placeholder certificate data.** No static tokens or role overrides.

```yaml
apiVersion: v1
kind: Config
clusters:
  - name: arn:aws:eks:us-east-1:123456789012:cluster/example-eks
    cluster:
      server: https://example.invalid
      certificate-authority-data: REPLACE_WITH_GENERATED_CA
contexts:
  - name: agent
    context:
      cluster: arn:aws:eks:us-east-1:123456789012:cluster/example-eks
      user: agent
      namespace: default
current-context: agent
users:
  - name: agent
    user:
      exec:
        apiVersion: client.authentication.k8s.io/v1beta1
        command: /opt/homebrew/bin/aws
        args: [--region, us-east-1, eks, get-token, --cluster-name, example-eks, --output, json]
```

## 5. File 3: `~/.config/pi-safe/config.json`

For local use keep the installed defaults. For AWS only set `kubernetes.enabled` to `false` below. For AWS + EKS use both. From the repo, `cp -i config/config.aws-eks.example.json ~/.config/pi-safe/config.json` copies the [full example](config/config.aws-eks.example.json); merge manually if customized. Replace placeholders, then restart Pi. Never put secrets in this file.

```json
{
  "preflight": "enforce",
  "pi": {
    "model": null,
    "clipboard_osc52": false
  },
  "sandbox": {
    "network_access": true,
    "deny_read": [
      "~/.docker/config.json",
      "~/.config/gh",
      "~/.config/gcloud",
      "~/.azure",
      "~/.netrc",
      "~/.zsh_history",
      "~/.bash_history",
      "~/.codex/auth.json"
    ],
    "extra_read_only": [],
    "extra_writable": []
  },
  "aws": {
    "enabled": true,
    "sso_profile": "company-sso",
    "agent_profile": "ai-agent-readonly",
    "account_id": "123456789012",
    "role_name": "AI-Agent-ReadOnly",
    "region": "us-east-1",
    "session_hours": 4,
    "refresh_minutes": 8
  },
  "kubernetes": {
    "enabled": true,
    "context": "agent",
    "namespace": "default"
  }
}
```

| Fields | Meaning |
| --- | --- |
| `pi.model`, `clipboard_osc52` | `null` keeps Pi's model; OSC 52 requests terminal clipboard writes. |
| `network_access` | Enable networking for models and cloud APIs. |
| `deny_read`, `extra_read_only`, `extra_writable` | Additional absolute or `~/` paths. Keep writable exceptions narrow. The example can affect GitHub CLI and Docker. |
| `sso_profile`, `agent_profile` | Source and target profile names from §3 without `profile `. |
| `account_id`, `role_name`, `region` | Target account as a string, role name (not ARN) and workload region. |
| `session_hours`, `refresh_minutes` | Local refresh window (hours) and maximum check interval (minutes), not STS lifetime. |
| `context`, `namespace` | Context and namespace to probe, not permission grants. |

### Built-in sandbox permissions

Empty path lists keep these rules. Pi-Sandbox adds your paths to the Codex `:workspace` profile; you don't need to repeat the built-ins.

| Paths | Access |
| --- | --- |
| Current workspace | Read/write, subject to Codex restrictions |
| `~/.aws`, `~/.kube`, `~/.ssh` | Denied |
| `~/.config/pi-safe`, `~/.local/bin` | Read-only |
| `~/.pi/agent` | Read/write for shared sessions, OAuth and locks, except below |
| `bin/`, `extensions/`, `git/`, `install/`, `skills/`, `settings.json` under `~/.pi/agent` | Read-only |

`model: null` keeps Pi's default model. Add read-only paths (for example a Node or tool installation outside the workspace) to `extra_read_only` only if a tool needs them. Blocking credential paths can prevent Docker, GitHub, Google Cloud and Azure CLI logins. Set `clipboard_osc52: true` only with a trusted terminal.

## 6. Daily use and verification

1. Host terminal A: `pi-aws-login`. Leave it open. Ctrl+C stops refresh and attempts to remove the shared file. It verifies the account and role before publishing credentials. AWS CLI may reuse cached sessions.
2. Terminal B in a project: run `pi-check`, inspect results, then `pi-safe` (or `pi` with override).
3. Inside Pi use `!pi-check` after a later login or policy change. For EKS, `!kubectl auth can-i delete pods -n default` (add `--context <name>` with §7) should print `no` (exit 1). This does not delete anything.

| `preflight` | Startup behavior |
| --- | --- |
| `off` (default, also when omitted) | Skip startup checks. Manual checks still work. |
| `warn` | Report failures and start Pi. |
| `enforce` | Refuse startup on unexpected results or `UNKNOWN`. |

Enabled checks run inside the same sandbox on every invocation, including `--version` and `--continue`. Directory listing should be denied for `~/.aws`, `~/.kube`, `~/.ssh`; missing directories can return `UNKNOWN`. Disabled integrations are skipped. **No dedicated credential file at startup?** Cloud probes are skipped, even in `enforce`. An existing but unusable file fails the identity check.

STS verifies identity, **not AWS delete permissions**. For EKS, expect `kubectl auth whoami` to return the agent role, Pod and log reads allowed in the configured context, and denial of Pod/Deployment/Service deletion, Deployment edits, Secret reads and Pod exec. Checks are a snapshot, not continuous enforcement. Manual checks never close an existing session.

## 7. Multiple accounts (optional)

Use this when Pi needs several AWS accounts or EKS clusters at once. It replaces §4.2 and the §5 JSON; do §1, §3 for each account and §4.1 for each cluster first. Never point an entry at an administrator role.

1. **Host `~/.aws/config`:** one SSO session, one source profile per account and one agent profile per account. Accounts sharing an SSO session need a single browser login.

```ini
[sso-session company]
sso_start_url = https://example.awsapps.com/start
sso_region = eu-west-1
sso_registration_scopes = sso:account:access

[profile company-dev]
sso_session = company
sso_account_id = 111111111111
sso_role_name = Example

[profile ai-agent-dev]
source_profile = company-dev
role_arn = arn:aws:iam::111111111111:role/AI-Agent-ReadOnly
role_session_name = pi-agent
duration_seconds = 1800

[profile company-prod]
sso_session = company
sso_account_id = 222222222222
sso_role_name = Example

[profile ai-agent-prod]
source_profile = company-prod
role_arn = arn:aws:iam::222222222222:role/AI-Agent-ReadOnly
role_session_name = pi-agent
duration_seconds = 1800
```

2. **Host `~/.kube/config`:** every cluster needs a context there. If one is missing, add it with any profile that can describe the cluster, for example `aws eks update-kubeconfig --profile company-dev --region us-east-1 --name dev-eks --alias DEV-EKS`. Admin contexts are fine to copy from: only the server, CA and token arguments are kept. Contexts that pass `--role-arn` or use another authenticator are refused.
3. **`~/.config/pi-safe/config.json`:** replace `aws` with an `accounts` list and `kubernetes` with a `clusters` list, as in the [multi-account example](config/config.multi-account.example.json). `name` is the profile Pi uses inside the sandbox (letters, digits, `_`, `-`; unique; not `default`). `context` is the host context name; `account` is the entry whose role that cluster uses.
4. **Host terminal:** `pi-kubeconfig`. It writes `sandbox-kubeconfig` from the listed host contexts and swaps only the identity: `aws eks get-token` runs with the absolute AWS CLI path and `AWS_PROFILE=<account name>`. An existing file is kept as `sandbox-kubeconfig.bak`. Rerun after editing `clusters`.
5. **Host terminal A:** `pi-aws-login`. It verifies every account; failures are printed with the AWS CLI error and left out, the rest are published.
6. **Terminal B in a project:** `pi-check`, then `pi`/`pi-safe`. Inside Pi always name the target: `aws --profile prod s3 ls`, `kubectl --context PROD-EKS get pods`. There is no default profile and no current context, so a bare command fails instead of reaching an unintended account.

`pi-check` and preflight verify each published account. For each cluster they first confirm with `kubectl auth whoami` that it authenticates as that account's role (a context wired to the wrong account fails), then probe permissions with `--context`. Accounts not published and clusters whose role has no access entry yet (`Unauthorized`) show `SKIPPED` and do not block `enforce`; an identity mismatch, `UNKNOWN` result or unexpected permission still does. Add accounts and clusters one by one; the single-account format keeps working unchanged.

## Update, uninstall and troubleshooting

Stop sessions first. From a trusted checkout, `git pull --ff-only && ./install.sh` refreshes scripts and paths, keeping configuration and override mode. `./uninstall.sh` removes managed commands, scripts and shared credentials, not user settings, kubeconfig or IAM/EKS grants. To revert override, uninstall, reinstall without the flag, then start a new shell.

- Command missing: verify PATH, `tools.json` and `type -a pi`. See [troubleshooting](docs/troubleshooting.md).
- `Clipboard unavailable`: use `pi-safe --tui-mode regular` or enable OSC 52 and terminal writes. In iTerm2 keep clipboard reads on Ask Each Time.
- AWS identity failure: stop and check §3. Kubernetes error: check [EKS access](docs/eks-setup.md), network, the context and `exec.env`. Never log in as admin inside Pi.
- Offline tests: `/usr/bin/python3 -m unittest discover -s tests -v` on macOS with Pi and Codex installed.

## Security limits

Use trusted projects and tools. Workspace writes are restricted but **other projects may still be readable**. Network access, shared Pi credentials, history, extensions and external services can expose data. Any sandboxed agent can copy the published role credentials. Sleep or forced termination may delay cleanup; deleting a file does not revoke issued tokens. IAM, EKS and RBAC enforce cloud permissions. [Security details](docs/security.md) · [MIT](LICENSE)
