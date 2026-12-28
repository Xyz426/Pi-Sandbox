# Security boundaries / 安全边界

- Treat the checkout, working directory, PATH, host profiles, Codex configuration, Pi extensions and executable targets as trusted. Install from a reviewed checkout. No protection from a compromised host or malicious tools. Keep the installation outside writable project roots.
- `:workspace` allows broad reads and some writes outside the project. `deny_read` adds blocks; do not use broad writable exceptions. Directory listing tests do not prove all file operations are blocked. The launcher does not confine external services, terminals, IPC or other apps.
- Pi shares `~/.pi/agent` with ordinary Pi. OAuth refresh requires write access to `auth.json`. Model keys including Bedrock, saved transcripts, trust records and project secrets can be accessible. Code or data saved by a sandbox session may later be used outside it. Network access enables data export. Do not run hostile projects.
- AWS is disabled by default, not blocked at the network level. Enabled sessions can read and copy the shared role credentials. Only IAM and cluster policies enforce actual permissions. Use explicit least privilege. An STS ARN is not proof of read-only access.
- `pi-check` is diagnostic, not a gate. `PI_SAFE_ACTIVE` only avoids nesting; it is not attestation. ALLOW/DENY are observations; UNKNOWN includes missing paths and failed probes. Exit zero covers only the configured checks, not every resource, namespace or verb.
- The refresh window is local, not revocation. Sleep, forced termination or power loss may delay cleanup. Stop the foreground helper before uninstalling; remove stale credentials only when no helper is running. Already issued tokens and cached logins may remain valid.

本工具减少误操作，不提供完全隔离。共享的 Pi 登录、历史记录和受限 AWS 凭证均可能被读取。切勿把未受信任的项目或脚本带到普通 Pi 执行。检查结果不能代替服务端 IAM、EKS 和 RBAC 授权；关闭刷新程序不等于撤销已签发的令牌。
