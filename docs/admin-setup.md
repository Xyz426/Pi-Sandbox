# Admin setup / 管理员配置

One-time cloud setup so Pi can use a restricted role. Do this once per account and once per cluster; users then only follow the [README](../README.md). Pi-Sandbox never creates cloud resources. Every command here changes IAM or EKS, so run it only with approval, from an admin profile (shown as `company-admin`), never from inside Pi. 以下操作会修改云端权限，只应由有权限的管理员在宿主机上执行。

Examples use account `111111111111`, region `us-east-1` and cluster `dev-eks`. Replace them. Managing these with Terraform/OpenTofu works the same way; if you later bring an existing role under Terraform, import it rather than letting it be deleted and recreated (see the note at the end).

## 1. Restricted role in each account / 每个账户一个受限角色

**IAM → Roles → Create role → Custom trust policy** in the target account. The trust policy decides who can assume the role. Use the full IAM ARN of the source role (the SSO permission-set role, including its path) from the IAM console, not an `arn:aws:sts::…:assumed-role/…` session ARN. Keep the condition: without it, any principal in the account that may call `sts:AssumeRole` could use the role.

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"AWS": "arn:aws:iam::111111111111:root"},
    "Action": "sts:AssumeRole",
    "Condition": {
      "ArnEquals": {
        "aws:PrincipalArn": "arn:aws:iam::111111111111:role/aws-reserved/sso.amazonaws.com/eu-west-1/AWSReservedSSO_Example_0123456789abcdef"
      }
    }
  }]
}
```

Name the role `AI-Agent-ReadOnly` (the name grants nothing). Then attach only the permissions Pi needs:

- **EKS only:** none. Cluster access comes from the access entry below, and `pi-kubeconfig` copies server and CA from the user's own kubeconfig.
- **Reading AWS resources:** a reviewed read-only policy. AWS's [AIDevOpsAgentAccessPolicy](https://docs.aws.amazon.com/aws-managed-policy/latest/reference/AIDevOpsAgentAccessPolicy.html) is convenient but **not strictly read-only** (it includes `support:CreateCase` and similar). `ReadOnlyAccess` can read data such as S3 objects. Choose deliberately.

Check from a host terminal (expect the agent role ARN, not an admin role):

```sh
aws sts get-caller-identity --profile ai-agent-dev --query Arn --output text
```

验证时应返回 `arn:aws:sts::111111111111:assumed-role/AI-Agent-ReadOnly/pi-agent`。返回其他角色就停止，检查信任策略和 SSO 登录。

## 2. EKS access entry on each cluster / 每个集群一条 Access Entry

The cluster's authentication mode must be `API` or `API_AND_CONFIG_MAP`. Review existing entries first; skip creation if the role already has one.

```sh
aws eks describe-cluster --profile company-admin --region us-east-1 --name dev-eks \
  --query cluster.accessConfig.authenticationMode
aws eks list-access-entries --profile company-admin --region us-east-1 --cluster-name dev-eks
```

Create the entry and grant view access (namespace scope is narrower than `type=cluster`):

```sh
role=arn:aws:iam::111111111111:role/AI-Agent-ReadOnly
aws eks create-access-entry --profile company-admin --region us-east-1 \
  --cluster-name dev-eks --principal-arn "$role" --type STANDARD
aws eks associate-access-policy --profile company-admin --region us-east-1 \
  --cluster-name dev-eks --principal-arn "$role" \
  --policy-arn arn:aws:eks::aws:cluster-access-policy/AmazonEKSViewPolicy \
  --access-scope type=namespace,namespaces=default
```

`AmazonEKSViewPolicy` does not include Secrets. Other policies or RBAC bindings may still grant more; `pi-check` only verifies that deleting and modifying workloads is denied. [Access entries](https://docs.aws.amazon.com/eks/latest/userguide/access-entries.html) · [Policy permissions](https://docs.aws.amazon.com/eks/latest/userguide/access-policy-permissions.html)

## Note: recreating the role / 角色重建

EKS access entries are bound to the role's internal ID, not just its name. If `AI-Agent-ReadOnly` is deleted and recreated (for example when Terraform creates it instead of importing the existing one), every existing access entry for it stops working and clusters return `Unauthorized`. Delete and recreate those entries. Users also need to wait for, or clear, AWS CLI's cached session for the old role (`~/.aws/cli/cache`).

角色删除重建后，原有 Access Entry 会失效（集群返回 `Unauthorized`），需要删掉重建。用户本地缓存的旧会话也会失效，等它过期或清理 `~/.aws/cli/cache` 即可。
