# AWS SSO / 受限角色

Host prerequisites: AWS CLI v2 with `configure export-credentials`, a working [SSO profile](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sso.html), and an approved [AssumeRole profile](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-role.html). The source needs permission to assume the target role and the target must trust the source. Have your administrator review the target's effective policies. Use only trusted host profiles. Reinstall after installing the CLI.

在宿主机 `~/.aws/config` 中增加受限角色 Profile。下面都是占位符，替换为你自己的值。不要把管理员 Profile 当成 `agent_profile`。

```ini
[profile agent]
source_profile = company-sso
role_arn = arn:aws:iam::123456789012:role/AgentViewer
role_session_name = pi-agent
duration_seconds = 1800
region = us-east-1
```

Replace the `aws` section in `~/.config/pi-safe/config.json`:

```json
{
  "enabled": true,
  "sso_profile": "company-sso",
  "agent_profile": "agent",
  "account_id": "123456789012",
  "role_name": "AgentViewer",
  "region": "us-east-1",
  "session_hours": 4,
  "refresh_minutes": 8
}
```

在普通终端执行 `pi-aws-login`，保持前台运行。配置首次启用后重启 `pi-safe`。在 Pi 内执行 `!pi-check`。之后刷新文件无需重启 Pi，新启动的 AWS CLI 会读取文件。不要输出凭证文件或 OAuth 链接。

Only commercial `arn:aws` assumed-role identities are supported. Account and role checks are **not** policy checks. Missing credentials should fail, never prompt you to log in as admin inside Pi. AWS CLI may return cached credentials. A failed refresh stops the session; repeat login after resolving the problem. See [limitations](security.md).
