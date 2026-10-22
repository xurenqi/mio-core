# 控制中心 · 电路工坊

最后更新：2026-10-22（Asia/Singapore，UTC+08:00）。

2026-10-22 连续运行闪烁修复：图纸仅在 SVG 结构实际改变时替换；输入、继电器及灯色复用按 ID 保存的节点，仅修改状态。无新事件时不重建日志。仿真推进不再切换控件禁用样式；仅初始化/换工程时禁用，计算中暂停保留可用，输入与手动操作串行处理。实际浏览器11项回归通过，图纸替换、状态列表替换、禁用切换均0，保留滚动位置。缓存入口更新为 app.js?ui=3；发布以对应 flash-fix 回执为准。

2026-10-22 加载修复：用户手机报告动态导入 `pyodide.asm.mjs` 失败，线上只读探测确认 `pyodide.mjs` 为 200、正确 JavaScript 类型且哈希一致，但主工厂模块请求超时。改用同字节 `engine-factory.js` 显式模块导入，再通过 `createPyodideModule` 参数传给 Pyodide，避免运行时生成原动态路径；未修改第三方代码或放宽访问权限。Worker 入口加版本查询避免旧缓存。线上修复结论以新发布回执及资源哈希核验为准，不能仅据本地 36 组通过认定手机已修复。

所有者入口 `/workbench`；首页链接“电路工坊”。沿用现有私人 Site，不另建应用、不扩展访问权限，不改变审批策略。

快速暂停/重开使用运行代次检查：旧的计算回执可以完成当前帧，但不能给新的运行状态追加第二套推进定时器。浏览器测试在真实计算外仅为 QA 注入400ms延迟，验证计算中输入/暂停与快速重开，部署代码没有该延迟。

页面容纳同源 `public/schematic/index.html`。所有运行时、标准库、Python 源码、示例、UI 均同源加载。Web Worker 中运行 Pyodide 314.0.7 和原仿真引擎，不向 VPS 排队每次按钮操作，不向服务器发送电路内容，不新增 VPS 服务和端口。关闭页面停止 Worker；无自动保存，工程应主动导出。

来源在 `../mio-schematic/workbench/`，通过 `sync_browser.py` 同步资产。`python-sources.json` 不含执行器、SSH 或密钥；仅包含五份绘图/仿真源码。`runtime-provenance.json` 记录官方发行包完整性与文件哈希，`source-provenance.json` 记录 Python 源码哈希。

验证包括控制中心 37 项回归、TypeScript、本机 7 项及 36 组 Python/WebAssembly 完整结果对比。实际部署与 UI 状态以 `../deployment/schematic-workbench-20261022/` 回执为准。
