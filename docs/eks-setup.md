# EKS / Kubernetes

First enable [AWS](aws-setup.md), install `kubectl`, then rerun `./install.sh`. Ask your cluster administrator for an [EKS access entry](https://docs.aws.amazon.com/eks/latest/userguide/access-entries.html) for the target IAM role, scoped to the required namespaces. Review both EKS policies and Kubernetes RBAC. This project does not modify cluster permissions.

在普通终端用受限 Profile 生成**独立** kubeconfig。示例仅用于首次创建，替换集群名、区域和 Profile，勿复制管理员 kubeconfig。

```sh
umask 077
file="$HOME/.config/pi-safe/sandbox-kubeconfig"
AWS_PROFILE=agent aws eks update-kubeconfig --name YOUR_CLUSTER --region us-east-1 --alias agent --kubeconfig "$file"
```

Before use, inspect the file locally. In `users[].user.exec`, use the trusted absolute AWS CLI path and `eks get-token` for this cluster. **Remove the `AWS_PROFILE` entry under `exec.env`** (remove `env` if empty). No static tokens, alternate profiles, role overrides or other credential plugins. This lets the CLI use the shared agent file. Do not publish this file.

编辑 `~/.config/pi-safe/config.json` 中的 `kubernetes` 部分：

```json
{"enabled": true, "context": "agent", "namespace": "default"}
```

Restart `pi-safe` and run `!pi-check` after `pi-aws-login`. The configured namespace is the **check scope**, not an access restriction. The check compares the current context, then uses `kubectl auth can-i` only. Expected: pod and log reads allowed; tested writes, exec and Secret reads denied. A context name alone does not verify a cluster's identity.
