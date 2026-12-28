# AWS SSO → dedicated agent role / 专用受限角色

Skip this page for local development. Pi-Sandbox never creates IAM resources. Use AWS CLI v2 with `configure export-credentials` and an existing [SSO profile](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sso.html). If you installed AWS CLI later, rerun `./install.sh`.

仅在宿主机操作。示例账号、区域和名称均需替换。如果已有专用角色，核对权限后从第 2 步开始。没有 IAM 管理权限时请联系管理员，不要改用管理员角色作为 Agent 身份。

Multiple accounts: share one named SSO session and configure a target role per account. [Setup](../README.md#multiple-environments) · [多账号配置](../README.zh-CN.md#多环境配置)

## 0. Host login / 宿主机登录

Run `aws configure sso --profile company-sso` or reuse an approved profile. Below is a sanitized `~/.aws/config` example, **not** a replacement for your file. The SSO region is where Identity Center runs, not necessarily the region hosting EKS. The example uses one account; in a cross-account setup use the source account here and in trust, and the target account for the agent role.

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
```

## 1. Create `AI-Agent-ReadOnly` / 创建 IAM 角色

In the target account: **IAM → Roles → Create role → Custom trust policy**. Have an administrator identify the source IAM role under IAM Roles. Copy its **full IAM ARN including its path**, not the temporary `arn:aws:sts::…:assumed-role/…` returned by STS. For Identity Center, the path can include the SSO region, which may differ from your application region.

信任策略决定谁能扮演该角色。把示例中的来源账号和 `aws:PrincipalArn` 替换成实际值。使用 IAM 控制台中来源角色的完整 ARN，不要直接复制 STS 会话 ARN。保留精确匹配条件；同一来源角色的其他获授权用户也可能扮演目标角色。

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

The account principal **must** remain restricted by the condition. Confirm the source has `sts:AssumeRole` permission on the exact target ARN. If the SSO role is recreated, review its new ARN. [AWS guidance on Identity Center roles](https://docs.aws.amazon.com/singlesignon/latest/userguide/referencingpermissionsets.html).

**Permissions / 权限策略**: choose a reviewed policy and name the target role `AI-Agent-ReadOnly`. The role name grants nothing. For an initial identity test, no service permissions are needed for `sts:GetCallerIdentity`. For example, to allow only cluster discovery by name, add this narrow permission to an otherwise empty target role:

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

上例只允许描述指定集群，不授予 Kubernetes API 权限。原型角色使用的 [AIDevOpsAgentAccessPolicy](https://docs.aws.amazon.com/aws-managed-policy/latest/reference/AIDevOpsAgentAccessPolicy.html) 由 AWS 维护，包含 `support:CreateCase`、`finops-agent:CreateConversation` 等写操作。它不是安装依赖。若要求严格只读，请按需授权并检查所有附加策略、内联策略及资源授权。Do not attach the prototype policy just to pass `pi-check`.

## 2. Configure the host / 宿主机 Profile

Append to `~/.aws/config` without replacing your SSO settings. `company-sso` is your existing login profile; `ai-agent-readonly` is a new [AssumeRole profile](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-role.html). Use the **target account** in `role_arn`. The 1,800 seconds are for one STS session, not the four-hour refresh window.

```ini
[profile ai-agent-readonly]
source_profile = company-sso
role_arn = arn:aws:iam::123456789012:role/AI-Agent-ReadOnly
role_session_name = pi-agent
duration_seconds = 1800
region = us-east-1
```

Verify outside Pi. Expect `arn:aws:sts::123456789012:assumed-role/AI-Agent-ReadOnly/pi-agent` with your target account. If it fails or returns a different role, stop. Check the trust policy, source permissions and SSO login.

```sh
aws sso login --profile company-sso
aws sts get-caller-identity --profile ai-agent-readonly --query Arn --output text
```

## 3. Configure Pi-Sandbox / 配置并验证

Replace only the `aws` section in `~/.config/pi-safe/config.json`. Use the exact target account ID as a string and role name, not an ARN. For AWS only, keep `kubernetes.enabled` false. For both services see the [full example](../config/config.aws-eks.example.json).

```json
{
  "enabled": true,
  "sso_profile": "company-sso",
  "agent_profile": "ai-agent-readonly",
  "account_id": "123456789012",
  "role_name": "AI-Agent-ReadOnly",
  "region": "us-east-1",
  "session_hours": 4,
  "refresh_minutes": 8
}
```

Run `pi-aws-login` in a separate host terminal. Keep it open. From a project directory run `pi-check`, then `pi-safe`. Stop refresh with Ctrl+C. The helper verifies the configured account and role before publishing credentials. `pi-check` checks identity, **not IAM delete permissions**. Only commercial `arn:aws` roles are supported.

首次启用后重启 `pi-safe`。普通终端运行 `pi-aws-login`，Pi 内运行 `!pi-check`。之后凭证轮换无需重启 Pi。不要分享凭证文件或 OAuth 链接。刷新失败会停止，已签发的凭证可能仍然有效。继续阅读：[EKS 单独授权](eks-setup.md) · [安全边界](security.md)。
