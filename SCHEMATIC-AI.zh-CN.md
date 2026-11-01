# 电路独立工程 AI 接口

最后更新：2026-11-01（Asia/Singapore，UTC+08:00）。

## 入口和使用

使用现有私人 Mio Core 控制中心插件，新增三个工具：

- `schematic_schema`：读取格式、示例及限额。
- `schematic_submit`：提交独立工程，返回 `request_id` 和 `pending`。
- `schematic_result`：查询本人任务；只有 `completed` 且 `ok:true` 才表示实际计算成功。

HTTPS 入口 `https://mio-core-control.bushymoose16.chatgpt.site/mcp` 沿用 Sites OAuth 与所有者身份检查。REST `GET /api/schematic` 返回格式；`POST /api/schematic` 提交同样参数并返回202；`GET /api/schematic?request_id=<id>` 查询结果。普通匿名HTTP、机器访问凭据和伪造身份不能提交用户任务。新工具是业务计算，不提供管理命令或文件读写，不改变原服务器规则/审批工具。

模拟调用示例（`model` 以 schema 示例或真实工程替换）：

```json
{"request_key":"unique-request-20261101-001","operation":"simulate","model":{},"events":[{"time_us":1000,"device":"SB1","pressed":true}],"time_us":50000,"include_svg":true,"include_trace":true}
```

校验仅接受 `request_key`、`operation:"validate"`、`model`。每次从初始状态计算，无实验会话；不读取/修改当前网页画布。`include_svg` 默认false，开启返回SVG；`include_trace` 默认true。保持真实内核返回的 snapshot/trace/diagnostics，不假定仿真即实物安全验证，不支持PLC扫描。

## 工程和资源边界

DC24V、表达式工程；`series`/`parallel` 至少两项，单触点使用 `{"contact":"SB"}`。单项组合会在接入层指出具体 `model.rungs[i].logic` 位置。带 `_grid` 的工程明确拒绝，避免已编辑接线与陈旧 rungs 不一致；需明确导出经过编译的表达式工程。

请求128KiB、设备128、触点512、线路128、输入事件500、单次60秒仿真；实际内核还会验证其他模型约束。单用户最多4个排队/运行任务，120秒租期，过期不重放；结果保留约24小时并在后续请求时清理。`request_key` 对本人幂等，相同键不同内容拒绝。超限结果返回失败，绝不静默截断成功。

## 部署与隔离

独立 `mio-app-mio-schematic-ai.service` 以低权限身份出站HTTPS每2秒领取专用计算任务，不监听端口，不修改原控制执行器。仅固定validate/simulate两种操作，不接受路径或代码。复用服务器候选版engine.py，子进程15秒超时、CPU10秒、地址空间192MiB；整体256MiB/CPU25%/16任务。新服务默认不开机自启，启动状态以服务器回执为准。

专用 `MIO_SCHEMATIC_AGENT_SECRET` 存 Sites secret；服务器0600配置由systemd credential传入；请求/响应HMAC绑定完整字节与nonce。计算子进程不继承认证环境。机器验收探针只能运行固定自保持样例，不能提交任意用户工程或读取用户结果。

54项站点回归、真实SQLite broker契约、10项Python执行器回归、类型检查及生产构建通过。实际上线和真实远程计算以本地主项目 `deployment/schematic-ai-control-20261101/` 回执为准；本文源码提交时仍处于发布准备。既有电路网页地址、访问范围与浏览器内核不变。
