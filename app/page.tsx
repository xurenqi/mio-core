import {requireChatGPTUser} from "./chatgpt-auth";
import {latestSnapshot} from "../lib/mio-server";
import {toolPayload} from "../lib/mio-core.mjs";
export const dynamic = "force-dynamic";
function size(bytes: number | null | undefined) {return bytes == null ? "未知" : `${(bytes / 1024 ** 3).toFixed(2)} GiB`;}
function probe(value: boolean | null | undefined) {return value == null ? "未知" : value ? "已检测到" : "未检测到";}
function time(value: string | null | undefined) {return value == null ? "未知" : new Date(value).toLocaleString("zh-CN", {timeZone: "Asia/Singapore", hour12: false});}
function count(value: number | null | undefined, unit: string) {return value == null ? "未知" : `${value.toLocaleString("zh-CN")} ${unit}`;}
function deletedSize(bytes: number | null | undefined) {
  if (bytes == null) return "未知";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KiB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MiB`;
  return `${(bytes / 1024 ** 3).toFixed(2)} GiB`;
}
const issueLabels: Record<string, string> = {proxy_not_running: "代理服务未运行", disk_space_low: "磁盘可用空间不足", inodes_low: "可用文件索引不足", health_check_failed: "健康检查失败"};
export default async function Home() {
  await requireChatGPTUser("/");
  let snapshot = null;
  try {snapshot = await latestSnapshot();} catch {}
  const server = toolPayload("get_server_status", {}, snapshot);
  const stale = "stale" in server && server.stale;
  const module = snapshot?.modules?.[0];
  const network = snapshot?.network;
  const maintenance = snapshot?.maintenance;
  const healthIssues: string[] = maintenance?.health_issues ?? [];
  const healthStatus = !maintenance ? "未知" : healthIssues.length
    ? healthIssues.map((issue) => issueLabels[issue] ?? "未知异常").join("、")
    : maintenance.last_health_at == null ? "未知" : "未报告异常";
  const stamp = snapshot ? time(snapshot.collected_at) : "等待首次上报";
  const probes: [string, boolean | null | undefined][] = [
    ["代理 TCP 443 监听", network?.tcp_443_listening],
    ["本机 DNS TCP 5353 监听", network?.tcp_5353_loopback_listening],
    ["本机 DNS UDP 5353 监听", network?.udp_5353_loopback_listening],
    ["默认路由", network?.default_route_present]];
  return <main className="mx-auto min-h-screen max-w-4xl px-5 py-9 sm:px-10 sm:py-14">
    <header className="mb-10 flex items-center justify-between gap-3">
      <a href="/" className="text-lg font-semibold tracking-tight">Mio Core<span className="ml-2 text-sm font-normal text-slate-500">控制中心</span></a>
      <span className="rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-800">私人控制中心</span>
    </header>
    <a href="/approvals" className="mb-6 flex items-center justify-between rounded-2xl border border-slate-200 bg-white p-5 text-sm font-medium">修改审批<span className="text-slate-500">查看 AI 的修改申请 →</span></a>
    <a href="/workbench" className="mb-6 flex items-center justify-between rounded-2xl border border-emerald-200 bg-emerald-50 p-5 text-sm font-medium">电路工坊 · Mio Schematic<span className="text-emerald-700">画电路、操作按钮、运行仿真 →</span></a>
    <section className="mb-8">
      <p className="mb-2 text-xs font-semibold uppercase tracking-widest text-slate-500">Singapore · Ubuntu</p>
      <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">维护进度，随时可查。</h1>
      <p className="mt-3 max-w-xl text-sm leading-7 text-slate-600">查看清理计划、最近执行结果和服务器状态。在手机 ChatGPT 中选择 Mio Core 插件，即可请求执行命令或编辑文件。服务器独立运行，电脑关闭后仍可使用。</p>
    </section>
    <div className={`mb-5 rounded-2xl border p-5 ${stale || !snapshot ? "border-amber-200 bg-amber-50" : "border-slate-200 bg-white"}`}>
      <div className="flex flex-wrap items-center justify-between gap-3"><p className="text-sm font-medium">{!snapshot ? "等待服务器连接" : stale ? "数据已过期，请勿当成实时状态" : "最近一次状态已收到"}</p>
        <a href="/" className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs">刷新</a></div>
      <p className="mt-2 text-xs leading-6 text-slate-500">采集时间：{stamp}（新加坡时间） · 约每 5 分钟更新</p>
    </div>
    <section className="mb-6 rounded-2xl border border-slate-200 bg-white p-6">
      <h2 className="text-base font-semibold">维护计划</h2>
      {maintenance ? <>
        <dl className="mt-4 grid gap-5 text-sm sm:grid-cols-2">
          <div><dt className="text-xs text-slate-500">每日清理 · {maintenance.cleanup_enabled ? "已启用" : "已暂停"}</dt><dd className="mt-2 text-2xl font-semibold">{maintenance.cleanup_daily_at}</dd><dd className="mt-1 text-xs leading-6 text-slate-500">新加坡时间（UTC+8） · 仅清理超过 {maintenance.retention_days} 天且符合删除条件的残留</dd></div>
          <div><dt className="text-xs text-slate-500">健康检查 · {maintenance.health_enabled ? "已启用" : "已暂停"}</dt><dd className="mt-2 text-2xl font-semibold">每 {maintenance.health_interval_seconds / 60} 分钟</dd><dd className="mt-1 text-xs leading-6 text-slate-500">最近检查：{time(maintenance.last_health_at)}</dd></div>
        </dl>
        <p className={`mt-5 rounded-xl px-4 py-3 text-sm leading-6 ${healthIssues.length ? "bg-amber-50 text-amber-900" : "bg-slate-50 text-slate-600"}`}>最近检查结果：{healthStatus}</p>
      </> : <p className="mt-4 text-sm leading-7 text-slate-500">维护状态尚未上报，当前计划和执行结果未知。</p>}
    </section>
    <section className="mb-6 rounded-2xl border border-slate-200 bg-white p-6">
      <h2 className="text-base font-semibold">最近清理结果</h2>
      <p className="mt-3 text-xs leading-6 text-slate-500">最近清理尝试：{time(maintenance?.last_cleanup_at)} · 新加坡时间</p>
      <dl className="mt-4 grid grid-cols-3 gap-3 text-sm">
        <div><dt className="text-xs text-slate-500">删除文件</dt><dd className="mt-2 break-words font-semibold">{count(maintenance?.deleted_files, "个")}</dd></div>
        <div><dt className="text-xs text-slate-500">释放空间</dt><dd className="mt-2 break-words font-semibold">{deletedSize(maintenance?.deleted_bytes)}</dd></div>
        <div><dt className="text-xs text-slate-500">清理错误</dt><dd className={`mt-2 break-words font-semibold ${maintenance?.cleanup_errors > 0 ? "text-amber-800" : ""}`}>{count(maintenance?.cleanup_errors, "次")}</dd></div>
      </dl>
      <p className="mt-4 text-xs leading-6 text-slate-500">仅展示最近一次结果。没有记录的项目显示为未知。</p>
    </section>
    <section className="grid gap-4 sm:grid-cols-3">
      {[["磁盘可用", size(snapshot?.system?.disk_free_bytes)], ["物理内存可用", size(snapshot?.system?.memory_available_bytes)], ["代理与 DNS", module?.active_state === "active" && module?.sub_state === "running" ? "运行中" : module?.active_state ?? "未知"]].map(([label, value]) =>
        <div key={label} className="rounded-2xl border border-slate-200 bg-white p-5"><p className="text-xs text-slate-500">{label}</p><p className="mt-3 text-2xl font-semibold tracking-tight">{value}</p></div>)}
    </section>
    <section className="mt-6 rounded-2xl border border-slate-200 bg-white p-6" aria-label="Swap 交换空间">
      <h2 className="text-base font-semibold">Swap 交换空间</h2>
      <dl className="mt-4 grid gap-4 sm:grid-cols-3">{[
        ["总量", snapshot?.system?.swap_total_bytes],
        ["已用", snapshot?.system?.swap_total_bytes != null && snapshot?.system?.swap_free_bytes != null ? snapshot.system.swap_total_bytes - snapshot.system.swap_free_bytes : null],
        ["可用", snapshot?.system?.swap_free_bytes],
      ].map(([label, bytes]) => <div key={String(label)}><dt className="text-xs text-slate-500">{label}</dt><dd className="mt-2 text-xl font-semibold">{size(bytes as number | null | undefined)}</dd></div>)}</dl>
      <p className="mt-4 text-xs leading-6 text-slate-500">Swap 使用磁盘缓解内存压力，速度慢于物理内存。数据随服务器采样更新；未上报时显示未知。</p>
    </section>
    <section className="mt-6 rounded-2xl border border-slate-200 bg-white p-6"><h2 className="text-base font-semibold">网络观察</h2>
      <dl className="mt-4 divide-y divide-slate-100 text-sm">{probes.map(([label, value]) => <div key={label} className="flex justify-between gap-4 py-3"><dt className="text-slate-600">{label}</dt><dd className="font-medium">{probe(value)}</dd></div>)}</dl>
      <p className="mt-3 text-xs leading-6 text-slate-500">监听状态仅是排查线索，不能代替手机到服务器的实际连通测试。</p>
    </section>
    <section className="mt-6 rounded-2xl bg-slate-900 p-6 text-slate-100"><h2 className="font-semibold">在 ChatGPT 中使用</h2>
      <p className="mt-3 text-sm leading-7 text-slate-300">安装并连接「Mio Core 控制中心」插件后，在新聊天里选择它，询问“查看清理计划和最近清理结果”或“检查服务器状态”。</p>
      <p className="mt-3 text-xs leading-6 text-slate-400">当前工具只提供状态查询。没有终端、配置读取、凭据读取或启停操作。</p>
    </section>
    <footer className="mt-8 text-xs leading-6 text-slate-400">Mio Core · 私有云端入口 · 采样数据不等于实时状态</footer>
  </main>;
}
