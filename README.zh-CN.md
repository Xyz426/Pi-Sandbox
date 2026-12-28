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

## 更新与卸载

先停止所有相关会话。在可信仓库目录运行 `git pull --ff-only && ./install.sh` 更新程序和工具路径。运行 `./uninstall.sh` 删除命令、脚本及共享临时凭证，保留个人配置、kubeconfig 和安装标记。不要把实际运行目录提交到 Git。

测试：`/usr/bin/python3 -m unittest discover -s tests -v`。需要 macOS、Pi 和 Codex，不需要 AWS 登录。
