# 月汐 V1.0 接入验收续点（未冻结）

日期：2026-11-29（Asia/Singapore）。本版本是接入检查点，不是已通过最终验收的 V1.0。

## 实际版本与范围

以腾讯云 `/opt/mio-yuexi/reme` 的 72 份实际 Python 源码为基线，补齐 Sites v52（95864b5c91eac7a4dccb36787b8cbc861d06c65b）之后的来源继承、遗忘标识、原生多只读工具调用等修复。源码导出 gzip/base64 传输包 SHA256 为 `189146fd43ac04cf7f1823bbc0cac75281134a6ef011d724fe89337ce908c4f9`。没有读取、提交模型凭据或正式记忆数据。

复用已通过隔离验收的 `/home/ubuntu/yuexi-v1-freeze-isolated-20261129`，部署自动整理的 `l4_preview_job.py`、`memory_maintenance_job.py`、`memory_pool_commit.py`。主动整理通过原签名队列进入同一个自主规划器，L4 查询仍单独取得阶段许可；结果回到原聊天工具调用，正式写入仍由聊天结束后的独立 write 任务完成。旧主动规划实现保留为 `run_legacy`，没有删除。

生产策略六项均为 false：`l32_keyword_filter`、`l32_document_protection`、`l32_history_state_block`、`l32_auto_replan`、`l32_require_savings`、`l32_hide_reference_metadata`。独立授权、来源及时间校验、版本和恢复边界未修改。

## 本轮证据

| 项目 | 实际结果 | 证据 |
| --- | --- | --- |
| 主动入口差异隔离验收 | 通过；L4 请求及 keep/proposed 均正确续接；没有记忆写入 | 腾讯云管理任务 `8afa3674-4a44-4423-a3a4-40dbf4bdbb69`；脚本 `test_v1_active_route.py` |
| 四份源码备份部署 | 成功；三项服务 active | `ec341c83-dff6-458f-ab36-9ce7d600048f` |
| 正式主动入口真实模型调用 | 链路走通，提案未通过 JSON 校验；不是完整整理成功 | 月汐签名任务 `3feec51eb3dc452f87c1620410b31c8c`，read，done，step=4，effects=[] |
| 实际模型计量 | DeepSeek → Qwen → DeepSeek，共三次 | Qwen compression 3872 输入/562 输出 token、4539ms；两次 DS 分别 1402/58、1417/115 token |
| Qwen 规划结果 | `pending_review / l4_json_invalid_syntax`，保持严格校验，没有重拟或强制提交 | 上述同一签名任务 |
| 空闲思考 | enabled=true、interval=60、DS 日额度剩余24、Qwen剩余2，last_wake_at=null | `yuexi_idle_get` 实际读回；未声称唤醒或扣减 |

月汐将 `l4_json_invalid_syntax` 解释为“L4 存储 JSON 语法错误”，该归因没有证据。实际错误来自规划器的严格 JSON 输出解析；本轮没有证明 L4 存储损坏。未保留被拒提案原文，不能进一步断言具体字符问题。

已通过的自动路线真实 Qwen/ReMe 联合验收（`e4a0e10e-9c74-4413-a661-1455781290d3`）和提交/重启/三次恢复（`a89318dd-a9f1-489a-9984-51e4a9e4db30`）直接引用既有记录，不重跑。旧 L2 确定性三阶段验收不替代真实模型完整签名链验收。

## 冻结前阻塞项

1. 真实主动整理本次返回不合法 JSON；严格解析拒绝保持有效。需要定位模型输出或参数问题，不能靠放宽解析、自动重拟或反复碰运气获得通过。
2. L2 真实 Qwen 初审 → DeepSeek 补证 → Qwen 复审的同一任务签名链尚未取得。现有待运行任务没有补证阶段，不重放带历史写入效果的旧任务。
3. 空闲唤醒依赖 `lib/control-server.ts` 的旧 `/api/control/poll` 钩子；该服务器轮询快照已陈旧。腾讯云使用 reverse-control，既有 `tencent-chatgpt-agent.service` 不存在；`yuexi-sites-bridge.service` 轮询的是另一个 Yuexi Sites 项目，不能直接代替当前控制中心的时钟。尚未接上有效无人值守时钟，也未验收模型调用、额度扣减和结束。不得以人工触发或页面访问代替。

## 备份与恢复

腾讯云部署前备份：`/var/backups/yuexi-v1-pre-final-20261129`，root 0700，包含 `/opt/mio-yuexi` 代码与 `/var/lib/mio-yuexi-reme` 状态副本，以及四份文件的 before/after 指纹。恢复源码时先停止服务及 socket、核对无执行中任务，再恢复对应源码和权限并启动；数据恢复必须另行核对当前版本，不能将旧备份覆盖本轮之后的真实记忆。

保留既有逐条 ReMe 版本恢复，不回放/撤销历史部分提交任务。未创建或推送 GitHub 仓库。非必要优化不进入本轮；以上三项是冻结阻塞项，不能列为 V1.1 非阻塞优化。
