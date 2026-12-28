# EKS / Kubernetes

Complete [AWS setup](aws-setup.md) first. Install `kubectl` and rerun `./install.sh` if installed later. Examples use `example-eks` in `us-east-1`, context `agent`, namespace `default`. Replace all sample values. Never copy an administrator kubeconfig by hand. Several clusters or accounts: see README §7, where `pi-kubeconfig` copies host contexts and replaces their identity with the agent role. 多集群或多账户请看 README 第 7 步。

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

Add a host context for the cluster with any profile that can describe it, then let `pi-kubeconfig` copy it with the agent identity. 宿主机 context 可以用管理员 Profile 创建，`pi-kubeconfig` 只保留地址和证书，身份替换为受限凭证。

```sh
aws eks update-kubeconfig --profile company-sso --region us-east-1 --name example-eks --alias agent
```

## 3. Verify / 验证

Set the `kubernetes` section of `~/.config/pi-safe/config.json`:

```json
{"enabled": true, "context": "agent", "namespace": "default"}
```

Then run `pi-kubeconfig` in a host terminal. 保存配置后在普通终端运行 `pi-kubeconfig`。

Start `pi-aws-login` outside Pi. From a project run `pi-check` and inspect the results. Restart `pi-safe` after configuration changes. In Pi run `!kubectl auth whoami -o jsonpath='{.status.userInfo.username}'` if supported. Confirm the agent role, not an admin. `!pi-check` uses `kubectl auth can-i` for selected actions only; no actual resource deletion. The configured namespace controls the probes, not authorization. 上下文名称不能证明身份；真正权限由 EKS 和 Kubernetes RBAC 决定。
