# Pi-Sandbox

[English](README.md) · [架构](docs/architecture.md) · [安全边界](docs/security.md)

在 macOS 上通过 Codex Sandbox 运行整个 Pi 及普通子进程。继续使用原来的登录、会话、Skills 和 Extensions，不需要 Docker、额外模型调用、常驻服务或第三方 Python 包。

**按用途选择步骤**：本地开发只做第 1–2 步；需要 AWS 再做第 3、5、6 步；需要 AWS + EKS 就按顺序做完。已有管理员配置好的云资源，不要重复创建。

```text
宿主机 ~/.aws/config → pi-aws-login → STS 校验角色 → 临时 credentials
                                                        ↓ 只读
~/.config/pi-safe/config.json → pi-safe → Codex 沙箱 → Pi → aws
                                      sandbox-kubeconfig → kubectl → aws eks get-token
```

## 1. 在 macOS 上安装

在可信的普通终端中操作，不要在 Pi 内安装。准备好 Xcode Command Line Tools（缺少时运行 `xcode-select --install`）、已登录模型的 [Pi](https://github.com/earendil-works/pi) 和 [Codex CLI](https://developers.openai.com/codex/cli/)。确认 `/usr/bin/python3` ≥ 3.9，`codex sandbox --help` 支持 `-P`。使用云功能另需 [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)，使用 EKS 还需 [kubectl](https://kubernetes.io/docs/tasks/tools/install-kubectl-macos/)。工具安装或路径变化后，重跑安装脚本。

```sh
git clone https://github.com/Xyz426/Pi-Sandbox.git
cd Pi-Sandbox
./install.sh
export PATH="$HOME/.local/bin:$PATH"
pi-safe --version
```

如有需要，把 PATH 设置加入 Shell 启动文件。不用 sudo。安装器复制程序，将检测到的绝对路径写入 `~/.config/pi-safe/tools.json`，按[本地模板](config/config.example.json)生成 `config.json`。**不会创建任何 AWS 或 EKS 资源。**

**可选：让 `pi` 默认进入沙箱。** 把上面的安装命令换成 `./install.sh --override`。它向普通文件 `~/.zshrc` 追加一行带标记的 PATH 设置，不覆盖原程序。重新打开 zsh，`type -a pi` 第一项应为 `~/.config/pi-safe/bin/pi`。先移除同名 alias 或函数。此后 `pi` 等同 `pi-safe`，`pi-native` 则运行**沙箱外的原版 Pi**。未继承此 PATH 或使用绝对路径的 IDE、Orca 仍需显式指定 `pi-safe`。

## 2. 本地开发

切换到要编辑的项目目录，别在用户主目录启动。执行 `pi-safe` 或 `pi-safe --continue`，原生 Pi 参数会继续传递。项目终端可以执行 `pi-check`，Pi 内使用 `!pi-check`。**只做本地开发，到这里就安装好了。**

使用多个账号或集群时，请先看[多环境配置](#多环境配置)，再按第 3–5 步操作。

## 3. AWS：创建专用 IAM Role 并配置两个 Profile

`AI-Agent-ReadOnly` 是示例中**由你或管理员创建**的角色，不是 AWS 自带的角色。无需新建 SSO 用户或长期密钥。以下均为占位值。示例假定同一账号；如果跨账号，SSO 和信任策略填写来源账号，Agent 角色和 EKS 使用目标账号。

### 3.1 宿主机 SSO 与角色信任关系

已有获准使用的 SSO Profile 可以直接复用；否则运行 `aws configure sso --profile company-sso`。向公司管理员确认登录地址、SSO 区域、账号和权限集名称。SSO 所在区域不一定是 EKS 所在区域。

在**目标账号**打开 **IAM → 角色 → 创建角色 → 自定义信任策略**。从 IAM 角色详情复制来源角色的完整 IAM ARN（包含路径），不要填 STS 返回的 `arn:aws:sts::…` 会话 ARN。替换下面两处来源账号和准确的角色路径。**不要删除 Condition**。同一来源角色的其他获授权用户也可能扮演目标角色。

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

确认来源角色有权对目标角色执行 `sts:AssumeRole`。将目标角色命名为 `AI-Agent-ReadOnly`。信任策略决定**谁能扮演它**，权限策略决定**它能做什么**。仅验证身份不需要额外的服务权限。本例为了生成 EKS 配置，可给目标角色添加以下最小权限策略：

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

这只允许描述指定集群，不授予 Pod 访问权限。项目原型用过 AWS 托管策略 [AIDevOpsAgentAccessPolicy](https://docs.aws.amazon.com/aws-managed-policy/latest/reference/AIDevOpsAgentAccessPolicy.html)，它包含 `support:CreateCase` 等写操作，**不是严格只读，也不是安装必需项**。如需更多权限，按需添加并检查实际授权。[AWS 配置补充说明](docs/aws-setup.md)

### 3.2 文件一：`~/.aws/config`（仅宿主机）

把下面几段合并到已有配置中，不要覆盖其他 Profile，也不要重复添加配置向导已经生成的 SSO 部分。`company-sso` 给人登录，`ai-agent-readonly` 负责扮演受限角色。不要用管理员 Profile 替代 Agent Profile。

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

在普通终端验证：

```sh
aws sso login --profile company-sso
aws sts get-caller-identity --profile ai-agent-readonly --query Arn --output text
```

预期是 `arn:aws:sts::123456789012:assumed-role/AI-Agent-ReadOnly/pi-agent`，账号应是你的目标账号。**不匹配就停止操作。** 当前仅支持商业分区 `arn:aws`。只使用 AWS 可跳到第 5 步。

## 4. EKS：为角色授权并生成独立 kubeconfig

### 4.1 集群访问授权

用目标账号里有授权管理权限的 Profile（示例为 `company-sso`）确认账号、集群、认证模式和已有条目：

```sh
aws sts get-caller-identity --profile company-sso --query Account --output text
aws eks list-clusters --profile company-sso --region us-east-1
aws eks describe-cluster --profile company-sso --region us-east-1 --name example-eks --query cluster.accessConfig.authenticationMode
aws eks list-access-entries --profile company-sso --region us-east-1 --cluster-name example-eks
```

**接下来的两条命令会变更云端授权，只能由获批的管理员执行。** 认证模式必须是 `API` 或 `API_AND_CONFIG_MAP`。如果是 `CONFIG_MAP`，请联系集群管理员。已有 Access Entry 就跳过创建。先核对已有策略和 RBAC，重新关联相同策略可能改变原有范围，其他授权也可能额外放行。这里使用目标 IAM Role ARN，不是临时 STS ARN。

```sh
role=arn:aws:iam::123456789012:role/AI-Agent-ReadOnly
aws eks create-access-entry --profile company-sso --region us-east-1 \
  --cluster-name example-eks --principal-arn "$role" --type STANDARD
```

只给需要的命名空间分配查看权限：

```sh
role=arn:aws:iam::123456789012:role/AI-Agent-ReadOnly
aws eks associate-access-policy --profile company-sso --region us-east-1 \
  --cluster-name example-eks --principal-arn "$role" \
  --policy-arn arn:aws:eks::aws:cluster-access-policy/AmazonEKSViewPolicy \
  --access-scope type=namespace,namespaces=default
```

### 4.2 文件二：`~/.config/pi-safe/sandbox-kubeconfig`

在普通终端生成**全新专用文件**。每条命令都明确指定文件，不改 `~/.kube/config`。`AWS_PROFILE-` 最后的减号表示移除该变量，避免 `aws eks get-token` 继续引用只有宿主机才能读取的 Profile，让它改用共享的受限凭证。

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

预期输出 `agent`。在新文件中只把 `command: aws` 改成 `command -v aws` 返回的可信绝对路径。保留生成的地址、证书和参数。**以下只展示结构，不要复制占位证书**，不要加入静态 Token 或额外的角色切换参数。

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

## 5. 文件三：`~/.config/pi-safe/config.json`

仅本地开发：保留默认配置。只用 AWS：把下面的 `kubernetes.enabled` 改为 `false`。AWS + EKS：两项都启用。在仓库目录运行 `cp -i config/config.aws-eks.example.json ~/.config/pi-safe/config.json` 可以复制[完整示例](config/config.aws-eks.example.json)。已有自定义配置请手动合并。替换占位值后重启 Pi，不要在这里写密钥、密码或 Token。

```json
{
  "preflight": "enforce",
  "pi": {
    "model": "openai/gpt-6.3-astra",
    "clipboard_osc52": true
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
    "extra_read_only": [
      "~/.codex/packages",
      "~/.hermes/node",
      "~/Library/LaunchAgents"
    ],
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

| 字段 | 填写说明 |
| --- | --- |
| `pi.model`、`clipboard_osc52` | `null` 沿用原模型；OSC 52 允许 Pi 请求终端写剪贴板。 |
| `network_access` | 是否允许联网访问模型和云 API。 |
| `deny_read`、`extra_read_only`、`extra_writable` | 额外禁读、只读、可写路径，用绝对路径或 `~/`。谨慎放开写入。示例可能影响 GitHub CLI、Docker。 |
| `sso_profile`、`agent_profile` | 第 3 步的来源、目标 Profile 名，不含 `profile ` 前缀。 |
| `account_id`、`role_name`、`region` | 目标账号的 12 位字符串、角色名（不是 ARN）、业务资源区域。 |
| `session_hours`、`refresh_minutes` | 本地刷新窗口（小时）、最长检查间隔（分钟）。不同于 STS 单次有效期 `duration_seconds`。 |
| `context`、`namespace` | 预期的当前上下文和检查范围，不授予权限。 |

### 内置沙箱权限

即使路径列表为空，以下规则仍然生效。Pi-Sandbox 在 Codex `:workspace` 策略上叠加用户配置，不必重复填写内置路径。

| 路径 | 权限 |
| --- | --- |
| 当前工作区 | 可读写，受 Codex 自身限制 |
| `~/.aws`、`~/.kube`、`~/.ssh` | 禁止访问 |
| `~/.config/pi-safe`、`~/.local/bin` | 只读 |
| `~/.pi/agent` | 可读写，用于共享会话、OAuth 和文件锁，下列路径除外 |
| `~/.pi/agent` 下的 `bin/`、`extensions/`、`git/`、`install/`、`skills/`、`settings.json` | 只读 |

若没有示例模型的使用权限，把 `model` 改为 `null`。`~/.hermes/node` 请按实际 Node 安装位置调整。禁读凭证目录可能影响 Docker、GitHub、Google Cloud 和 Azure CLI 登录。示例开启了 OSC 52 剪贴板写入请求，请仅在可信终端使用。

### 多环境配置

用[多环境模板](config/config.multi-env.example.json)替代单账号示例。**每个沙箱会话都能使用全部已配置身份**，不限于 `default_profile`。调整配置前先停止 Pi 和 `pi-aws-login`。

1. **宿主机 AWS（第 3 步）：** 保留一个 `[sso-session company]`，每个账号各配一组来源和受限 Profile，例如 `company-dev` → `agent-dev`、`company-staging` → `agent-staging`、`company-prod` → `agent-prod`。分别调整 `sso_account_id`、`source_profile`、`role_arn` 和区域。所有来源都用 `sso_session = company`，逐一核对目标 ARN。
2. **EKS（第 4 步，可选）：** 每个集群单独授权。用以下命令替代第 4.2 步，创建全新的专用文件。按实际情况替换集群名和区域。每个用户的 `AWS_PROFILE` 都要指向沙箱内的名称，而非宿主机 Profile。仍需按第 4.2 步把每处 `command: aws` 改成可信绝对路径。

```sh
(
  set -eu
  umask 077
  file="$HOME/.config/pi-safe/sandbox-kubeconfig"
  if [ -e "$file" ] || [ -L "$file" ]; then echo 'File exists; review it first.'; exit 1; fi
  add_cluster() {
    aws eks update-kubeconfig --profile "$1" --region "$2" --name "$3" \
      --alias "$4" --user-alias "$4" --kubeconfig "$file"
    kubectl --kubeconfig "$file" config set-credentials "$4" --exec-env="AWS_PROFILE=$5"
  }
  add_cluster agent-dev us-east-1 example-qa qa-agent dev
  add_cluster agent-dev us-east-1 example-console console-agent dev
  add_cluster agent-staging us-east-1 example-staging staging-agent staging
  add_cluster agent-prod us-west-2 example-prod prod-agent prod
  kubectl --kubeconfig "$file" config use-context qa-agent
)
```

3. **Pi-Sandbox（第 5 步）：** 参照模板编辑 `config.json`。`sso_session` 对应宿主机的会话名，`agent_profile` 对应宿主机受限 Profile，`profiles` 下的键名才是沙箱内名称。删除不用的条目。`default_context` 必须与专用文件当前 Context 一致，`namespace` 只指定检查范围。不使用 EKS 时设置 `kubernetes.enabled` 为 `false`。
4. **验证（第 6 步）：** 运行一次 `pi-aws-login`，全部角色校验成功才替换 `credentials`。`aws-config` 只保存各 Profile 的区域。刷新失败会清除共享凭证。多集群检查要求 `kubectl auth whoami` 返回预期的 STS 角色 ARN；自定义用户名可能导致 `enforce` 拒绝启动。

在 Pi 中显式指定环境，不自动识别：

```sh
!aws sts get-caller-identity --profile staging
!kubectl --context staging-agent get pods -n default
```

## 6. 日常使用与验证

1. 普通终端 A：`pi-aws-login`，保持运行。先校验账号与角色，再发布临时凭证。AWS CLI 可能复用缓存。Ctrl+C 停止并尝试清理文件。
2. 终端 B：进入项目目录，执行 `pi-check` 查看结果，再运行 `pi-safe`（覆盖安装后可用 `pi`）。
3. 如果之后才登录或权限发生变化，在 Pi 内执行 `!pi-check`。EKS 用户可再执行 `!kubectl auth can-i delete pods -n default`，预期 `no`（退出码 1），不会删除资源。

| `preflight` | 启动行为 |
| --- | --- |
| `off`（默认，未配置也视为此值） | 不自动检查，仍可手动检查。 |
| `warn` | 结果异常时警告，继续启动。 |
| `enforce` | 任何已执行的检查不符合预期或结果为 `UNKNOWN` 时拒绝启动。 |

启用后，每次启动（包括 `--version` 和 `--continue`）都在同一个沙箱内检查。预期禁止列出 `~/.aws`、`~/.kube`、`~/.ssh`，目录不存在可能返回 `UNKNOWN`。未启用的集成直接跳过。**启动时专用凭证文件不存在，哪怕是 `enforce`，也会跳过云检查。** 文件存在但身份无法验证则判定失败。

STS 只验证身份，**不检查 AWS 删除权限**。EKS 预期当前 Context 匹配，允许读取 Pod 和日志；拒绝删除 Pod、Deployment、Service，修改或更新 Deployment，读取或列出 Secrets，以及 Pod exec。检查只是当前快照，不持续拦截。手动检查不会关闭已有会话。

## 更新、卸载与排错

先停止所有相关会话。在可信仓库运行 `git pull --ff-only && ./install.sh` 更新程序和路径，已有配置与覆盖模式会保留。`./uninstall.sh` 删除工具命令、脚本及共享临时凭证，保留个人配置、kubeconfig 和云端授权。恢复原生 `pi`：卸载后不带 `--override` 重新安装，打开新终端。

- 找不到命令：检查 PATH、`tools.json` 和 `type -a pi`。详见[常见问题](docs/troubleshooting.md)。
- `Clipboard unavailable`：试用 `pi-safe --tui-mode regular` 或启用 OSC 52 并允许终端写剪贴板。建议 iTerm2 读取权限保持 Ask Each Time。
- 身份异常：停止并核对第 3 步。集群访问失败：检查 [EKS 授权](docs/eks-setup.md)、网络、Context 和 `exec.env`。不要在 Pi 内登录管理员账号。
- 本地测试：安装 Pi 和 Codex 后运行 `/usr/bin/python3 -m unittest discover -s tests -v`，无需 AWS 登录。

## 安全边界

仅使用可信项目和程序。工作区写入受限，但**其他项目可能仍可读取**。联网、共享的 Pi 登录、会话、扩展和外部服务可能暴露数据。沙箱内程序能复制已发布的受限角色凭证。休眠或强制终止可能延迟清理，删除文件也不会撤销已签发的凭证。最终权限由 IAM、EKS 和 RBAC 控制。[详细说明](docs/security.md) · [MIT](LICENSE)
