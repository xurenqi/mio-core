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


## 2026-10-22 · 任务管理器风格性能概览

最后更新：2026-10-22（Asia/Singapore）。

首页将物理内存与Swap并排展示为紧凑性能卡，统一百分比、用量条、总量和可用数值；手机端纵向排列。资源概览前置，缩短说明，保留维护与导航。物理内存已用为总量减MemAvailable估算，明确包含可回收缓存；未知数据保持未知，零Swap不除零，不虚构历史曲线。仅网站展示改动，服务器采集器及服务未改。验证与实际发布以本工作区DESIGN-RESULT.md为准；VPS文档未同步，F盘主项目未同步。
## 2026-10-22 · 本地工程检查与星港下载入口待办

最后更新：2026-10-22（Asia/Singapore，UTC+08:00）。

本次仅同步本地工程说明，未修改业务代码、运行构建、测试或部署，未访问 GitHub、读取凭据文件或重新核查线上/VPS。仅本地更新/服务器未同步。

- cloud-control 实际使用根目录 app/，不是 src/app/。app/page.tsx 为控制中心首页，含审批及电路工坊入口；app/workbench/page.tsx 嵌入 public/schematic/index.html。已检查页面未发现星港入口。
- package.json、vite.config.ts、.openai/hosting.json 为工程与托管配置入口；dist/server/wrangler.json 是本地生成产物，不是线上部署成功证据。vite.config.ts 本地预览存在模拟认证，不能据本地页面可打开判断线上认证通过。
- app/chatgpt-auth.ts 提供登录检查；lib/control-server.ts 的 actor() 进一步校验所有者身份。下载接口必须自行检查所有者权限，不能仅依赖入口页面登录，也不能把私有文件放入 public/。
- 现有 cloud-control-agent/file_ops.py 仅处理最多 1 MiB 的普通单链接 UTF-8 文件，read_file 最多返回 32 KiB 且可能截断。它不是完整二进制下载接口。
- 星港已有 starport/starport_export.py 按需离线 ZIP 导出；没有 HTTP 监听。现有导出限制不改变星港接受任何形式文件数据的要求；本次没有运行导出或核验服务器状态。
- 线上差异尚未实测。AI_CONTEXT.md 与 deployment/schematic-workbench-20261022/ 中记录的部署回执、提交号及资源哈希可用于后续核对；历史说明或本地构建产物不能单独证明当前线上与源码一致。

若实施服务器私有文件下载，需按最终传输方案复核以下候选清单，而非视为已批准或已完成的实现：cloud-control/app/page.tsx（入口）；新增 app/api/downloads/[id]/route.ts 与 lib/download-server.ts（所有者鉴权、固定文件 ID 白名单、响应头与禁止缓存）；如复用任务队列，再修改 lib/control-protocol.mjs、lib/control-server.ts、cloud-control-agent/agent.py、file_ops.py 及对应 tests/control.test.mjs、tests/control-server.test.mjs、cloud-control-agent/test_control.py。下载需明确完整性、大小限制、路径与符号链接保护；不得把任意路径或凭据交给浏览器。若仅导出浏览器内生成的 SVG/JSON，则主要检查 public/schematic/app.js，无需据此扩展 Agent。

## 2026-10-23 · 星港私有归档下载（本地实现）
    
最后更新：2026-10-23（Asia/Singapore，UTC+08:00）。

本地新增首页星港入口及 /starport 归档列表；GET /api/downloads 与 GET /api/downloads/[id] 都调用现有 actor() 校验所有者身份。文件使用 SHA256 作为固定 ID，R2 键限定为 starport/archives/<sha256>.zip，不接收浏览器提供的服务器路径。下载流式返回 ZIP、attachment、private/no-store、nosniff 和 X-Archive-SHA256。

POST /api/starport/upload 使用独立 MIO_STARPORT_UPLOAD_SECRET 的 HMAC-SHA256，签名绑定协议版本、时间戳、方法、固定接口路径及归档 SHA256；90 秒窗口。上传验证声明长度、实际长度、ZIP 标识及完整字节哈希。相同 ID 重传仅写入相同字节。首版每个 ZIP 上限 8 MiB；这是传输边界，不改变星港接受任何形式文件数据的要求。列表每页50项。归档不自动执行、解压或删除；不提供网页触发服务器导出功能。

新增 starport/starport_upload.py 是 Linux 按需上传器，只接受固定 exports 目录中的 ZIP 文件名，逐级拒绝符号链接，要求普通单链接文件。stdin 输入 JSON，字段 upload_secret 对应专用上传签名密钥，site_bypass_token 对应平台机器访问凭据；不得在命令参数、日志或文档中写实际值。上传只访问固定 HTTPS Site，禁止跟随重定向，不安装服务或定时任务。仅对已生成归档上传，未修改或声称加固原 starport_export.py。导出器原有并发/文件变化边界仍需后续单独验证。

涉及源码：
- cloud-control/app/page.tsx；新增 app/starport/page.tsx。
- 新增 cloud-control/app/api/downloads/route.ts、app/api/downloads/[id]/route.ts、app/api/starport/upload/route.ts。
- 新增 cloud-control/lib/starport.mjs、lib/download-server.ts、tests/starport.test.mjs。
- cloud-control/.openai/hosting.json 将 r2 声明为 BUCKET；cloudflare-env.d.ts 增加专用上传密钥类型。类型中原已有 BUCKET。
- 新增 starport/starport_upload.py。未修改 Agent 文本文件协议或现有任务审批。

验证：41 项 Node 回归通过（含4项星港测试：二进制逐字节往返、签名/时间/大小/哈希拒绝、固定ID和缺少存储、真实 actor 逻辑下匿名/非所有者拒绝）；TypeScript 无输出类型检查通过；本地生产构建成功并识别新增页面与接口；Python AST 语法检查通过；上传器模拟网络验证签名、二进制内容、回执、非法文件名和拒绝重定向通过（未实际上传）。未进行浏览器视觉验收、真实 Linux 上传或线上端到端验证。

部署状态：仅本地实现/服务器未同步/未部署。R2 是源码声明，尚未创建线上存储、配置上传密钥或安装服务器上传器；尚无真实归档上传和下载成功回执。下一步需要配置私有 BUCKET 与专用运行时密钥、以受保护方式向上传器提供机器凭据，部署后验证匿名拒绝、所有者下载和本地/下载完整哈希一致。保持 Site 仅所有者可访问；不为此开放服务器入站端口。当前生成的 server-guide.generated.mjs 未重新生成或发布，不将本地说明当成线上准入规则已更新。


## 2026-10-23 · 星港下载发布准备

最后更新：2026-10-23（Asia/Singapore，UTC+08:00）。

本轮已核实站点仅所有者可访问，使用 Cloudflare 托管源码（不使用 GitHub）。发现远端已到 91de4d9，已快进并保留首页性能卡及 Swap 校验；说明追加冲突保留双方内容。新增星港页面、所有者下载接口、独立 HMAC 上传接口及 BUCKET 绑定源码。专用上传密钥已写入 Sites 秘密环境配置 revision 3，不在文档中记录值；只有新部署后才应用。先前41项回归和类型检查/构建通过，合并后重新验证。发布结果以后续回执为准，目前服务器上传程序未安装、未提供真实归档，服务器说明未同步。原导出器未修改或重新加固。

待完成：生产发布、线上认证拒绝检查、真实归档上传与完整哈希核验；服务器写入按既有审批处理。不新增常驻服务、端口、定时任务，不改代理/DNS。站点查询曾意外返回机器访问凭据，原始工具结果被输出；后续过滤敏感字段，需轮换该机器凭据，尚未执行轮换。


## 2026-11-05 · 电路工坊入口统一到独立新版

最后更新：2026-11-05（Asia/Singapore，UTC+08:00）。

用户已授权发布。本轮在正式托管源码9d2fb1e上合并已审核入口改动，保留此前独立AI计算接口等现有功能。首页电路工坊链接直达 https://mio-schematic-guest.xuren-qib.chatgpt.site ，文案标明独立新版；旧 /workbench 保留登录与actor所有者检查，通过后临时重定向至同一地址。redirect置于鉴权catch外，避免被捕获为鉴权失败。保持原Site及仅owner访问策略，未改环境配置。

原public/schematic资产保留用于回退，不删除或更新旧引擎。已打开旧页面的未保存草稿不会迁移，离开前应导出JSON；独立新版保留自身登录检查。本轮不包含此前触控取消候选，不改仿真内核、VPS、控制执行器或代理DNS。F盘原仓库未覆盖，服务器说明未同步。

本地候选语法与模拟鉴权流程检查已通过（所有者跳转、匿名/非所有者阻止、重定向不被catch吞掉）；正式源码构建与回归随发布流程运行。部署是否成功以本聊天outputs部署回执为准，本文为发布前源码记录，不将准备状态称为上线成功。


## 2026-11-05 · 删除已停用的内置电路工坊静态资源

最后更新：2026-11-05（Asia/Singapore，UTC+08:00）。

用户明确要求删除旧工坊以减少空间。本次移除public/schematic/下18个已停用静态文件，合计14,894,757字节（约14.2MiB），包括旧HTML/JS/CSS、示例、Python源码载荷和Pyodide运行时。删除前确认app/lib/scripts/tests除历史说明外无资源路径引用；首页与/workbench已转至独立新版。保留独立网站、控制中心登录与跳转、独立AI计算接口及Git历史，不修改VPS或F盘研究源码，不清除浏览器缓存或历史部署存储。此容量是源码静态资源大小，不代表平台计费空间实际下降量。

按原仅owner访问策略发布。检查与构建随官方发布流程执行，成功与否以本聊天outputs清理部署回执确认；未拿到成功回执前不称线上删除完成。服务器说明未同步。此前“保留旧资源”记录为历史状态，本条替代其当前结论；旧/schematic/index.html不再提供，旧/workbench书签仍跳转新版。
