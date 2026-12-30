# Pi-Sandbox

[English](README.md) · [配置参考](docs/configuration.md) · [管理员配置](docs/admin-setup.md) · [安全边界](docs/security.md)

在 macOS 的 Codex 沙箱里运行 [Pi](https://github.com/earendil-works/pi)。Pi 照常使用原来的登录、会话、Skills 和 Extensions，但默认读不到 `~/.aws`、`~/.kube` 和 `~/.ssh`。需要时，它可以通过受限角色**只读**访问一个或多个 AWS 账户和 EKS 集群。不需要 Docker、常驻服务或 pip 包。

## 为什么开发 Pi-Sandbox？

[Pi](https://github.com/earendil-works/pi) 没有内置完整的权限审批和沙箱机制，而是让用户通过扩展或外部工具实现。调研多种方案后，我们选择直接复用 OpenAI 维护的 [Codex Sandbox](https://developers.openai.com/codex/permissions)，无需自行维护 macOS 底层沙箱策略，也不用修改 Pi 或 Codex 源码。

## 相比 Claude Code 和 Codex 的原生沙箱，多了什么？

本地沙箱可以禁止读取凭证文件，却不能把管理员角色变成只读角色。**Pi-Sandbox 额外提供可选的 AWS 身份管理和 EKS 权限检查**，让 Agent 无需使用你的管理员凭证也能访问获授权的云资源。

| 功能 | [Claude Code Bash 沙箱](https://code.claude.com/docs/en/sandboxing) | Codex Sandbox | Pi-Sandbox |
| --- | --- | --- | --- |
| 文件系统和网络访问控制 | 支持 | 支持 | 复用 Codex |
| 禁止访问 `~/.aws`、`~/.kube` 和 `~/.ssh` | 可配置 | 可配置 | 默认禁止 |
| 校验 AWS 账号及角色，刷新临时凭证 | — | — | `pi-aws-login` |
| 检查 EKS Context 和 Kubernetes 权限 | — | — | `pi-check` 和可选的启动自检 |

仅比较本地 CLI 原生沙箱。`—` 表示沙箱本身不负责这项工作，不代表无法通过外部工具或企业集成实现。

## 工作原理

```text
宿主机终端                                              沙箱（Pi）
~/.aws/config  ─ pi-aws-login ─ 校验角色 ─→ 临时凭证 ──────→ aws --profile <账户>
~/.kube/config ─ pi-kubeconfig ──────────→ sandbox-kubeconfig → kubectl --context <集群>
config.json    ─ pi / pi-safe ─ 启动检查 ──────────────────→ Pi
```

## 1. 安装

需要 macOS、Xcode Command Line Tools（`xcode-select --install`）、已登录模型的 Pi，以及较新的 [Codex CLI](https://developers.openai.com/codex/cli/)。访问云资源还需要 [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) 和 [kubectl](https://kubernetes.io/docs/tasks/tools/install-kubectl-macos/)。在普通终端里执行，不要在 Pi 里执行：

```sh
git clone https://github.com/Xyz426/Pi-Sandbox.git
cd Pi-Sandbox
./install.sh --override   # 或 ./install.sh：保留原来的 pi，用 pi-safe 启动沙箱
```

打开一个新终端。用了 `--override` 时，`pi` 进入沙箱，`pi-native` 是原版 Pi；没用时请运行 `pi-safe`。提示找不到命令时，把 `export PATH="$HOME/.local/bin:$PATH"` 加进 `~/.zshrc`。

**只做本地开发？** 到这里就装好了：`cd` 进项目目录（不要在用户主目录），运行 `pi`。

**文件权限**：在 `~/.config/pi-safe/config.json` 中检查 `sandbox.deny_read` 和 `sandbox.extra_read_only`。删除规则可能暴露凭证或允许修改 Pi 本身。若需保护 Docker、GitHub、Google Cloud 或 Azure 凭证，可按需将 `~/.docker/config.json`、`~/.config/gh`、`~/.config/gcloud` 或 `~/.azure` 加入 `deny_read`。修改后重启 Pi。

## 2. 连接 AWS 和 EKS（可选）

每个 AWS 账户里需要一个受限角色（例如 `AI-Agent-ReadOnly`），每个集群需要给它建 EKS Access Entry。还没人建过的话，看[管理员配置](docs/admin-setup.md)。不要给 Pi 用管理员角色。

**a. 每个账户加一个 Agent Profile** 到 `~/.aws/config`，放在原有 SSO Profile 旁边：

```ini
[profile ai-agent-dev]
source_profile = company-dev          # 该账户已有的 SSO Profile
role_arn = arn:aws:iam::111111111111:role/AI-Agent-ReadOnly
role_session_name = pi-agent
duration_seconds = 1800
```

**b. 确认每个集群在 `~/.kube/config` 里有 context**（用任何 Profile 创建都行，包括管理员；它的身份不会被复制）：

```sh
aws eks update-kubeconfig --profile company-dev --region us-east-1 --name dev-eks --alias DEV-EKS
```

**c. 列出账户和集群**：替换 `~/.config/pi-safe/config.json` 里的 `aws` 和 `kubernetes` 两段。从[示例](config/config.multi-account.example.json)开始；只有一个账户时，列表里写一项就行：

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

`name` 是 Pi 里 `--profile` 用的名字；`context` 是第 b 步的 context 名；`account` 指定该集群用哪个账户的角色。

**d. 生成沙箱用的 kubeconfig**（修改 `clusters` 后重新运行）：

```sh
pi-kubeconfig
```

它复制所列的每个 context，只把身份换成受限角色。

## 3. 日常使用

1. 终端 A：`pi-aws-login`。只有 SSO 会话过期时才会打开浏览器。保持运行；它会校验并定时刷新所有账户，运行 `session_hours`（默认 4 小时）后自动退出。Ctrl+C 可提前停止。退出时都会删除凭证。
2. 终端 B，进入项目目录：`pi`。

在 Pi 里要明确指定目标：`aws --profile dev s3 ls`、`kubectl --context DEV-EKS get pods`。没有默认值，所以命令不会误连到其他账户。

运行 `pi-check`（Pi 里用 `!pi-check`）查看哪些能用：

```text
AWS dev: AI-Agent-ReadOnly (identity only)
Context DEV-EKS, namespace: default
  delete pods: DENY
  ...
Context PROD-EKS: SKIPPED (Unauthorized: no EKS access entry for this role)
```

`SKIPPED` 表示路径不存在或云端检查未执行，不代表已验证拒绝访问。在 `config.json` 里设置 `"preflight": "enforce"` 后，如果身份不对，或角色能删除、修改工作负载，Pi 会拒绝启动。详见[配置参考](docs/configuration.md#startup-checks)。

## 更新、卸载与帮助

- **更新**：先停止 Pi 和 `pi-aws-login`，再运行 `git pull --ff-only && ./install.sh`。首次从旧版升级会将原有内置路径保护补入现有列表，之后不再补回你主动删除的规则。
- **卸载**：`./uninstall.sh`。配置和 kubeconfig 保留在 `~/.config/pi-safe`。
- **`pi-aws-login` 跳过了某个账户**：那一行会显示 AWS CLI 的报错。常见原因：缺少 Agent Profile、角色不信任你的 SSO 角色，或角色重建后本地缓存的会话失效。
- **Orca 中无法选中文字或用 `Cmd+C` 复制**：先试 `pi-safe --tui-mode regular`。若有效，在 `~/.pi/agent/settings.json` 中设置 `"tuiMode": "regular"` 并重启 Pi。此设置对原生 Pi 和 Pi-Sandbox 都生效。
- **`/copy` 提示 `Clipboard unavailable`**：在 `~/.config/pi-safe/config.json` 中将 `pi.clipboard_osc52` 设为 `true`，并在可信终端中允许 OSC 52 写入。
- **Git Worktree 无法创建 `index.lock`？** 参见[工作区继承配置](docs/configuration.md#workspace-inheritance)。关闭继承放宽的不只是 Git 保护。
- **更多**：[常见问题](docs/troubleshooting.md) · [配置参考](docs/configuration.md) · [架构](docs/architecture.md)
- **测试**：`/usr/bin/python3 -m unittest discover -s tests -v`（需要 macOS、Pi 和 Codex，不需要 AWS 登录）。

## 安全边界

只用于可信项目。写入限制在工作区内，但**其他项目仍可能被读取**。Pi 可以联网，并共享你的 Pi 登录和历史记录。沙箱里的任何程序都能复制已发布的只读凭证。云端权限最终由 IAM、EKS 和 RBAC 决定。[详细说明](docs/security.md) · [MIT](LICENSE)
