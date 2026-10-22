# Swap 显示更新 · 接手状态

最后更新：2026-10-22（Asia/Singapore，UTC+08:00）。

用户要求现有 Mio Core 网站显示 Swap。服务器此前已启用 /swapfile-mio-2g，2 GiB；本次不是再次创建 Swap。

准备文件：prepared/app/page.tsx、prepared/lib/mio-core.mjs、prepared/tests/mio-core.test.mjs；cloud-agent/collector.py、test_collector.py。源自 F:\Mio Core 对应文件；尚未与线上源码合并。

新增从 /proc/meminfo 读取 SwapTotal/SwapFree，字节为单位。网站校验兼容旧上报，两项 Swap 必须同时存在；拒绝负值、非数值及 free 大于 total。首页显示总量、已用、可用并说明磁盘交换速度与采样；物理内存可用明确命名。没有 Swap 指标时显示未知，零总量显示零。

15项 Node 状态校验测试和32项 Python 采集测试通过。没有完成 TypeScript/网站构建或真实浏览器验证。

源码 helper 读取私人 Git 仓库失败：沙箱 getaddrinfo thread failed；提升网络权限后 Connection was reset，正在以 HTTP/1.1 重试。尚无成功源码打开或发布回执。不要覆盖线上当前版本或将准备结果称已上线。

后续：成功通过 Sites helper 打开同一 project_id appgprj_6ad62e430108819189011c95a0a6eb5b，核对最新源码后合并、构建并发布私人网站。随后通过 Mio Core 接受当次规则、使用真实审批/临时授权部署采集器（备份并核对当前哈希），更新服务器主说明，等待既有采样上报并验证真实 Swap 字段。不得改凭据、采样频率、代理DNS或控制执行器。

本次仅当前工作区准备；F盘主项目、服务器文档、服务器采集器均未同步。网站访问权限未修改。

## 当前验证进展
最后更新：2026-10-22（Asia/Singapore）。源码仓库连接已恢复并确认与准备基线一致；38项网站测试、32项采集器测试、TypeScript检查及生产构建通过。此前连接失败为历史阶段。当前正在打包发布，实际上线以Sites部署回执为准；采集器尚待受控部署和真实采样验证。


## 2026-10-22 · 任务管理器风格性能概览

最后更新：2026-10-22（Asia/Singapore）。

首页将物理内存与Swap并排展示为紧凑性能卡，统一百分比、用量条、总量和可用数值；手机端纵向排列。资源概览前置，缩短说明，保留维护与导航。物理内存已用为总量减MemAvailable估算，明确包含可回收缓存；未知数据保持未知，零Swap不除零，不虚构历史曲线。仅网站展示改动，服务器采集器及服务未改。验证与实际发布以本工作区DESIGN-RESULT.md为准；VPS文档未同步，F盘主项目未同步。
