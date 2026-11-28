# L3.2 长任务续接修复

日期：2026-11-29（Asia/Singapore）。基于 Sites v55 / be355fb9，按 Notion 已验证续点接入，不扩展记忆架构。

## 根因及改动

实际 Sites 源码没有固定5步限制。lib/auto-memory-runner.mjs 的时间片为25秒，结束后若任务仍queued即无条件cancel；常见网络往返使部分任务恰好在step5被取消。此取消分支已删除，25秒时间片保留。

运行中只查状态；仅queued、waiting_for_permit=true、最新step合法时按同一task_id进入原callRemeTask的prepare→commit。阶段键稳定，独立授权、epoch、scope、step、短时permit、撤销、nonce去重不变。不确定、准备中或提交中记录不自动换新键；只有明确busy回执（原执行器在claim前拒绝、未发动作）可在下一批获得新许可。

使用现有reme_tasks/reme_runs持久记录保存待续状态，没有新增表、队列、工具或后台调度服务。新任务采用专用请求键前缀，续接仅选本次发布后接入的任务，严格匹配内部任务标记和当前授权代次；不接管历史queued、cancelled或uncertain任务。每批至多查看两项待续任务，时间到保留原游标，不取消部分提交。

普通聊天成功后复用原background回调：有新的auto_memory_ready则先持久提交该来源；没有新来源也可续接本用户当前待续任务。自动整理与主动整理后的write任务共用此入口。正常聊天不等待后台完成。长任务可在后续已授权聊天或显式任务调用继续；不承诺页面关闭后平台支持无限后台续跑。既有空闲调度未改。

## 保留24步边界

规划前按当前已用step，预留最多3次L4读取及对应规划，共1+2×3=7阶段，剩余用于逐文件提交。固定本任务的maintenance_batch_limit并随任务持久化，避免续接时改变语料范围。无前置阶段时本批至多17份文件；若已经转存2份，则至多15份：2+7+15=24。其余完整文件保持不动，后续批次处理。主动整理后的独立提交子任务重新从step0开始，原最多18份提交仍在24步内。

memory_pool_commit在pool_cursor=0时再检查剩余阶段是否足以提交整个选定池；不够则在首次池写入前结束为stage_budget_exceeded，不扩大底层安全上限，不部分写入后重放。

## 复用已通过结果与新增差异检查

- 不重跑Notion中af4816dc-3d3c-41dc-9f1a-182904963d35：原持久队列+真实ReMe，超过5阶段、重开同一队列后继续完成，保留遗漏文件及L4。该项原有边界仍为隔离测试，不冒称Sites生产所有者端到端。
- 不重跑原来源遗漏12项、实际ReMe提交、E5向量一致性或真实模型整理测试。
- 新增Sites差异检查5项通过：7阶段跨时间片并重开D1保持原任务与逐步许可；不确定响应不产生新键；旧任务不接管；明确busy的后续许可与撤销；运行中及未待许可仅观察；内部标记按字面匹配防通配误选。使用实际SQL、callRemeTask和签名校验，模拟远端合同，零真实模型/正式记忆写入。
- 新增Python预算边界检查通过，回执aaebf0c0-6a3c-497b-bc8d-e8e6b69a2ffc：完整文件有界选择；18项池在step7时于首次写入前拒绝，零模型、零ReMe调用。未重跑原持久化长池验收。

## 源码与部署

已同步腾讯云最新adapter.py/yuexi_e5.py独立移植，以及l32_pool_selection.py/l4_preview_plan.py来源遗漏保护，未覆盖已部署修复。最新75份Python逐文件指纹见production-source-manifest-long-resume-20261129.json。

腾讯云三文件预算修复部署回执386ef305-f30e-4915-b94d-aa8b9aee651d；无运行任务时备份至/var/backups/yuexi-l32-long-resume-20261129，重启原socket/service，三服务active，月汐MCP状态在线。只替换l32_transfer.py、l4_preview_job.py、memory_pool_commit.py，不改策略开关或授权。

旧取消和旧queued任务未恢复、重放或撤销；本轮没有主动发起正式整理，没有模型调用。Sites内部Git保存原版本用于回退，腾讯云保留源码备份和现有ReMe版本快照。未创建或推送GitHub仓库。此报告只涵盖长任务续接，既有空闲唤醒外部403问题不在本轮处理范围，不据此宣称整个V1.0冻结。
