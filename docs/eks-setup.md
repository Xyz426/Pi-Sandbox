# EKS / Kubernetes

Complete [AWS setup](aws-setup.md) first. Install `kubectl` and rerun `./install.sh` if installed later. Examples use `example-eks` in `us-east-1`, context `agent`, namespace `default`. Replace all sample values. Never copy an administrator kubeconfig.

## 1. Authorize the IAM role / 授权目标角色

**Cloud changes:** only an authorized administrator should run the create/associate commands. Use an approved provisioning profile (shown as `company-sso`), not the agent. First confirm the account, authentication mode and existing entries. Use the IAM role ARN, not an STS session ARN.

```sh
aws sts get-caller-identity --profile company-sso --query Account --output text
aws eks list-clusters --profile company-sso --region us-east-1
aws eks describe-cluster --profile company-sso --region us-east-1 --name example-eks --query cluster.accessConfig.authenticationMode
aws eks list-access-entries --profile company-sso --region us-east-1 --cluster-name example-eks
```

Requires `API` or `API_AND_CONFIG_MAP`. If `CONFIG_MAP`, stop and consult the administrator. Skip creation if the role already has an entry. Review existing grants before changing anything: associating a policy again can change its scope. Other policies or RBAC bindings may grant broader access.

仅在确认目标账号、集群、授权范围后由管理员执行下列变更。已存在的条目不重复创建。同名策略可能改变现有作用域；先审查已有授权。

```sh
role=arn:aws:iam::123456789012:role/AI-Agent-ReadOnly
aws eks create-access-entry --profile company-sso --region us-east-1 \
  --cluster-name example-eks --principal-arn "$role" --type STANDARD
```

```sh
role=arn:aws:iam::123456789012:role/AI-Agent-ReadOnly
aws eks associate-access-policy --profile company-sso --region us-east-1 \
  --cluster-name example-eks --principal-arn "$role" \
  --policy-arn arn:aws:eks::aws:cluster-access-policy/AmazonEKSViewPolicy \
  --access-scope type=namespace,namespaces=default
```

[Access entries](https://docs.aws.amazon.com/eks/latest/userguide/access-entries.html) · [Policy permissions](https://docs.aws.amazon.com/eks/latest/userguide/access-policy-permissions.html)

## 2. Generate an isolated kubeconfig / 独立配置

Multiple contexts: **set** each user's `AWS_PROFILE` instead of removing it. Follow [these steps](../README.md#multiple-environments) instead of §§2–3. 多环境请改用[多集群步骤](../README.zh-CN.md#多环境配置)，不要删除 `AWS_PROFILE`。

Use a fresh file and the agent profile with `eks:DescribeCluster`. In a host terminal run:

```sh
(
  set -e
  umask 077
  file="$HOME/.config/pi-safe/sandbox-kubeconfig"
  if [ -e "$file" ] || [ -L "$file" ]; then echo 'File exists; review it first.'; exit 1; fi
  aws eks update-kubeconfig --profile ai-agent-readonly --region us-east-1 \
    --name example-eks --alias agent --user-alias agent --kubeconfig "$file"
  kubectl --kubeconfig "$file" config set-credentials agent --exec-env=AWS_PROFILE-
  kubectl --kubeconfig "$file" config current-context
)
```

This edits only the new file. AWS CLI can add `AWS_PROFILE` to `exec.env`; it selects a host-only profile instead of the shared credentials. The trailing `-` removes that one variable. In the new file, replace only `command: aws` with the trusted absolute path from `command -v aws`, keeping all generated `args`. Do not add static tokens or other role overrides.

只处理新生成的专用配置。保留 AWS 返回的地址和证书；`exec` 应执行可信 AWS CLI 的 `eks get-token`。完整结构见 [README 示例](../README.zh-CN.md)。非默认命名空间请同步设置当前上下文的 namespace，例如：

```sh
kubectl --kubeconfig "$HOME/.config/pi-safe/sandbox-kubeconfig" config set-context agent --namespace=default
```

## 3. Verify / 验证

Set the `kubernetes` section of `~/.config/pi-safe/config.json`:

```json
{"enabled": true, "context": "agent", "namespace": "default"}
```

Start `pi-aws-login` outside Pi. From a project run `pi-check` and inspect the results. Restart `pi-safe` after configuration changes. In Pi run `!kubectl auth whoami -o jsonpath='{.status.userInfo.username}'` if supported. Confirm the agent role, not an admin. `!pi-check` uses `kubectl auth can-i` for selected actions only; no actual resource deletion. The configured namespace controls the probes, not authorization. 上下文名称不能证明身份；真正权限由 EKS 和 Kubernetes RBAC 决定。
