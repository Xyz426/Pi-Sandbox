# Pi-Sandbox

[English](README.md) · [安全边界](docs/security.md) · [架构](docs/architecture.md)

用 macOS 上的 Codex Sandbox 运行整个 Pi 和普通子进程。无需 Docker、额外模型调用或常驻服务。AWS 和 EKS 默认关闭。

**适用于可信项目。** 默认允许联网，沿用 Pi 登录、会话和扩展。工作区主要限制写入，其他项目的 `.env` 等文件可能仍可读。工具不会自动把 AWS 角色变成只读角色。

## 安装

先准备好 `/usr/bin/python3` ≥ 3.9（Xcode Command Line Tools）、已登录的 [Pi](https://github.com/earendil-works/pi) 和支持 `codex sandbox -P` 的 [Codex CLI](https://developers.openai.com/codex/cli/)。不要使用 sudo。已有手工安装版本请先看[迁移说明](docs/troubleshooting.md)。

```sh
git clone https://github.com/Xyz426/Pi-Sandbox.git
cd Pi-Sandbox
./install.sh
export PATH="$HOME/.local/bin:$PATH"
pi-safe --version
pi-check
```

如有需要，把上面的 PATH 设置加入 `~/.zshrc`。之后切换到实际项目目录再运行：

- `pi-safe`：启动 Pi；`pi-safe --continue` 继续会话。不要在用户主目录启动。
- `pi-check`：从项目终端执行；在 Pi 中用 `!pi-check`。`UNKNOWN` 表示未能验证，不代表拒绝。
- `pi-aws-login`：可选，在另一个普通终端运行。默认维护 4 小时，每隔最多 8 分钟检查一次，Ctrl+C 提前结束。

## 让 pi 默认进入沙箱（可选，仅 zsh）

安装时改用 `./install.sh --override`。打开新的 zsh 终端，运行 `type -a pi`，第一项应为 `~/.config/pi-safe/bin/pi`。此后 `pi --continue` 默认进入沙箱；`pi-native` 则运行**不受沙箱保护**的原版 Pi。

安装器只向普通文件 `~/.zshrc` 追加一行带标记的 PATH 配置，不替换原程序。请先移除同名 alias 或函数。更新时保留此模式；如需恢复，停止会话，运行 `./uninstall.sh && ./install.sh` 并重新打开终端。未继承这个 PATH 或直接使用绝对路径的 IDE、Orca 等仍需显式指定 `pi-safe`。

## 配置

编辑 `~/.config/pi-safe/config.json`，修改后重启 Pi。安装器不会覆盖已有配置。`model` 为 `null` 时沿用 Pi 默认模型。需要 iTerm2 代理复制时设置 `clipboard_osc52: true`。额外路径使用绝对路径或 `~/`。默认禁止访问 `~/.aws`、`~/.kube` 和 `~/.ssh`。

1. [配置 AWS SSO 和受限角色](docs/aws-setup.md)
2. [配置 EKS 和检查权限](docs/eks-setup.md)
3. [旧版迁移与常见问题](docs/troubleshooting.md)

## AWS：先创建 Agent 专用角色（可选）

**`AI-Agent-ReadOnly` 是需要你或 AWS 管理员创建的 IAM Role，不是 AWS 默认角色。** 安装器不创建云资源。不使用 AWS 时，保留 `aws.enabled: false` 即可。

```text
宿主机 SSO Profile (company-sso) → sts:AssumeRole → AI-Agent-ReadOnly
                                              → 沙箱只使用该角色的临时凭证
```

1. 在目标账号打开 **IAM → 角色 → 创建角色 → 自定义信任策略**，只信任获准的 SSO 来源角色。确认来源有权对目标角色执行 `sts:AssumeRole`。不需要新建 SSO 用户或长期密钥。
2. 给新角色绑定经审核的最小权限策略。原型使用 AWS 托管的 [AIDevOpsAgentAccessPolicy](https://docs.aws.amazon.com/aws-managed-policy/latest/reference/AIDevOpsAgentAccessPolicy.html)，它允许 `support:CreateCase` 等写操作，**不是严格只读**。严格只读场景请使用自定义策略。
3. 按[信任策略、Profile 和配置示例](docs/aws-setup.md)设置宿主机 `~/.aws/config` 和 `~/.config/pi-safe/config.json`。`sso_profile` 是登录来源，`agent_profile` 是扮演受限角色的 Profile，两者不能混用。
4. 普通终端运行 `pi-aws-login`，项目终端运行 `pi-check`。确认账号和角色符合预期。使用 EKS 还需要[单独授权该角色](docs/eks-setup.md)。

## 启动时自动检查权限

在 `~/.config/pi-safe/config.json` **最外层**添加或修改 `"preflight": "enforce"`，与 `"pi"`、`"sandbox"` 同级。更新不会覆盖旧配置；缺少该项等同于 `off`。下一次启动生效。以下是配置片段，不要覆盖其他字段：

```json
{
  "preflight": "enforce",
  "pi": {"model": null, "clipboard_osc52": false}
}
```

| 模式 | `pi-safe` 或覆盖安装后的 `pi` |
| --- | --- |
| `off`（默认） | 不自动检查，可随时运行 `!pi-check` |
| `warn` | 在沙箱内检查，结果异常时警告并继续启动 |
| `enforce` | 在同一沙箱内先检查；结果不符或 `UNKNOWN` 时退出，不启动 Pi |

开启检查后，每次启动（包括 `--continue`、`--version`）都向标准错误输出报告，不调用模型。配置无效或沙箱无法启动时，任何模式都不会回退到原生 Pi。`pi-native` 不受此限制。

- **本地**：列出 `~/.aws`、`~/.kube`、`~/.ssh` 应被拒绝。目录不存在属于 `UNKNOWN`，不是隔离成功。
- **AWS**：启用后用 STS 核对账号和角色。身份不符、过期或无法验证时不再查询 Kubernetes。**不检查 AWS 删除权限**。
- **Kubernetes**：启用后核对当前 Context，在配置的 namespace 内并发执行只读的 `kubectl auth can-i`。预期允许获取 Pod 和日志；拒绝删除 Pod、Deployment、Service，修改或更新 Deployment，获取或列出 Secrets，以及 Pod exec。任何一项不符都算失败。不会实际删除资源。
- **跳过条件**：未启用的集成不检查。启用了 AWS 但专用 `credentials` 文件不存在时，跳过云检查，允许本地检查通过后启动。若文件存在但身份无法验证，`enforce` 会阻止启动。

**这是启动时的快照，不持续拦截命令。** 先登录再启动才能做完整检查：终端 A 执行 `pi-aws-login`，终端 B 在项目目录执行 `pi-safe`。若先启动后登录，或凭证、权限后续变化，请在 Pi 内执行 `!pi-check`。手动检查只报告，不关闭已运行的 Pi。真正禁止删除依赖 IAM、EKS 与 RBAC。

## 更新与卸载

先停止所有相关会话。在可信仓库目录运行 `git pull --ff-only && ./install.sh` 更新程序和工具路径。运行 `./uninstall.sh` 删除命令、脚本及共享临时凭证，保留个人配置、kubeconfig 和安装标记。不要把实际运行目录提交到 Git。

测试：`/usr/bin/python3 -m unittest discover -s tests -v`。需要 macOS、Pi 和 Codex，不需要 AWS 登录。
