# Mio Core 云端只读入口

本项目是与个人电脑独立的私有 Sites 服务。VPS 通过出站 HTTPS 上报最小状态，ChatGPT 通过 Sites OAuth 连接 MCP。没有入站管理端口、SSH 连接、命令队列、配置/凭据读取或服务启停工具。

## 接口

- `POST /mcp`：四个只读工具 `get_server_status`、`list_modules`、`get_module_status`、`network_diagnostics`。发现接口没有私有数据；工具调用必须有平台注入的用户身份，并受 Site owner-only 访问策略保护。
- `POST /api/ingest`：服务器上报；平台机器访问凭据加独立 HMAC-SHA256 签名。固定 schema、16 KiB 限制、五分钟签名窗口，较旧采样不能覆盖新采样。
- `GET /api/status` 和 `/`：有用户身份才可读取状态；机器访问凭据不提供用户身份。

每个回复包含采集时间。超过十分钟未更新标记为过期，没有数据时显示等待上报，不将未知状态当成服务故障或正常。

手机页面优先展示每日清理时间（新加坡时间）、保留天数、五分钟健康检查、最近检查结果和最近一次清理尝试的删除数量、释放空间及错误数。`get_server_status` 同时返回这份 `maintenance` 摘要，仍然只有四个只读工具。摘要或单项记录为 `null` 时显示未知，不冒充正常或零删除；云端仅保留最近一份快照，不提供完整历史记录。

## 存储与鉴权

D1 仅保存 `singapore-cloud` 最新一份安全快照。平台负责登录/OAuth和访问策略；应用进一步区分用户读取权限与机器上传权限。Site 必须保持仅所有者可访问。

`MIO_INGEST_SECRET` 只通过 Sites 运行时 secret 配置。VPS 的专用机器凭据位于 `/etc/mio-core/cloud-report-auth.json`，root 0600，通过 systemd LoadCredential 提供给非 root 上报器。凭据不进入本仓库、网页代码、构建参数或聊天输出。

主机采集器和部署入口位于上级工作区的 `cloud-agent/`；统一任务定义在 `maintenance/policy.json`。上报器没有独立 timer，统一控制中心每五分钟分派固定服务。

## 验证

`node --test tests/mio-core.test.mjs` 检查 schema、签名、权限判断、工具白名单和过期语义。生产还需验证匿名/错误签名/机器伪造身份被拒绝，再通过已连接插件实际调用只读工具。手机可用性以同一账户/空间中的实际调用结果为准。

## Swap 显示
最后更新：2026-10-22（Asia/Singapore）。首页显示 Swap 总量、已用和可用（GiB），数据来自 /proc/meminfo。兼容旧采集器，未上报显示未知。保持现有采样间隔、认证和权限。
