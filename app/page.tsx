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

function Resource({title, subtitle, total, available, color}: {title: string; subtitle: string; total?: number | null; available?: number | null; color: string}) {
  const known = total != null && available != null && total >= 0 && available >= 0 && available <= total;
  const used = known ? total! - available! : null;
  const percent = known && total! > 0 ? Math.round(used! / total! * 100) : known ? 0 : null;
  return <article className="min-w-0 rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
    <div className="flex items-start justify-between gap-4"><div><h3 className="text-base font-semibold text-slate-900">{title}</h3><p className="mt-1 text-xs text-slate-500">{subtitle}</p></div><span className="text-xs tabular-nums text-slate-500">{size(total)}</span></div>
    <div className="mt-7 flex items-baseline gap-2"><strong className="text-4xl font-medium tracking-tight text-slate-900 tabular-nums">{percent == null ? '—' : percent}<span className="ml-1 text-lg text-slate-400">%</span></strong><span className="text-xs text-slate-500">{known ? '已用' : '等待采样'}</span></div>
    <div className="mt-4 h-3 overflow-hidden rounded-sm bg-slate-100" role="meter" aria-label={title+'使用率'} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent ?? undefined} aria-valuetext={percent == null ? '未知' : percent+'%'}><div className="h-full rounded-sm" style={{width: `${percent ?? 0}%`, backgroundColor: color}} /></div>
    <dl className="mt-5 grid grid-cols-2 gap-4 border-t border-slate-100 pt-4"><div><dt className="text-xs text-slate-500">已用{title === '物理内存' ? '（估算）' : ''}</dt><dd className="mt-1 text-lg font-medium tabular-nums">{size(used)}</dd></div><div><dt className="text-xs text-slate-500">可用</dt><dd className="mt-1 text-lg font-medium tabular-nums">{size(available)}</dd></div></dl>
  </article>;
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
  return <main className="mx-auto min-h-screen max-w-5xl px-5 py-9 sm:px-10 sm:py-10">
    <header className="mb-10 flex items-center justify-between gap-3">
      <a href="/" className="text-lg font-semibold tracking-tight">Mio Core<span className="ml-2 text-sm font-normal text-slate-500">控制中心</span></a>
      <span className="rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-800">私人控制中心</span>
    </header>
    <a href="/tencent" className="mb-6 flex items-center justify-between rounded-2xl border border-slate-200 bg-white p-5 text-sm font-medium">腾讯云 · 43.142.144.10<span className="text-slate-500">连接状态与修改审批 →</span></a>
    <a href="/approvals" className="mb-6 flex items-center justify-between rounded-2xl border border-slate-200 bg-white p-5 text-sm font-medium">新加坡服务器修改审批<span className="text-slate-500">查看 AI 的修改申请 →</span></a>
    <a href="https://mio-schematic-guest.xuren-qib.chatgpt.site" className="mb-6 flex items-center justify-between rounded-2xl border border-emerald-200 bg-emerald-50 p-5 text-sm font-medium">电路工坊 · Mio Schematic<span className="text-emerald-700">前往独立新版 · 画电路与运行仿真 →</span></a>
    <a href="/starport" className="mb-6 flex items-center justify-between rounded-2xl border border-slate-200 bg-white p-5 text-sm font-medium">星港 · 文件下载<span className="text-slate-500">查看项目归档 →</span></a>
    <section className="mb-8">
      <p className="mb-2 text-xs font-semibold uppercase tracking-widest text-slate-500">Singapore · Ubuntu</p>
      <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">服务器概览</h1>
      <p className="mt-3 max-w-xl text-sm leading-7 text-slate-600">资源使用、服务状态与维护记录，一处查看。</p>
    </section>
    <div className={`mb-5 rounded-2xl border p-5 ${stale || !snapshot ? "border-amber-200 bg-amber-50" : "border-slate-200 bg-white"}`}>
      <div className="flex flex-wrap items-center justify-between gap-3"><p className="text-sm font-medium">{!snapshot ? "等待服务器连接" : stale ? "数据已过期，请勿当成实时状态" : "最近一次状态已收到"}</p>
        <a href="/" className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs">刷新</a></div>
      <p className="mt-2 text-xs leading-6 text-slate-500">采集时间：{stamp}（新加坡时间） · 约每 5 分钟更新</p>
    </div>
    <section className="mb-7" aria-label="服务器性能">
      <div className="mb-4 flex items-center justify-between"><h2 className="text-lg font-semibold">性能概览</h2><span className="text-xs text-slate-400">最近采样</span></div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Resource title="物理内存" subtitle="RAM · 运行中的工作空间" total={snapshot?.system?.memory_total_bytes} available={snapshot?.system?.memory_available_bytes} color="#8b5cc7" />
        <Resource title="Swap" subtitle="磁盘交换 · 内存不足时的缓冲" total={snapshot?.system?.swap_total_bytes} available={snapshot?.system?.swap_free_bytes} color="#2586c5" />
      </div>
      <div className="mt-4 grid gap-4 sm:grid-cols-2"><div className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-5 py-4"><span className="text-sm text-slate-500">磁盘可用</span><strong className="font-medium tabular-nums">{size(snapshot?.system?.disk_free_bytes)}</strong></div><div className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-5 py-4"><span className="text-sm text-slate-500">代理与 DNS</span><strong className="font-medium text-slate-700">{module?.active_state === 'active' && module?.sub_state === 'running' ? '● 运行中' : module?.active_state ?? '未知'}</strong></div></div>
      <p className="mt-3 text-xs leading-6 text-slate-400">物理内存已用按总量减可用估算，包含可回收缓存。Swap 使用磁盘，两者独立计量。</p>
    </section>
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
    <section className="mt-6 rounded-2xl border border-slate-200 bg-white p-6"><h2 className="text-base font-semibold">网络观察</h2>
      <dl className="mt-4 divide-y divide-slate-100 text-sm">{probes.map(([label, value]) => <div key={label} className="flex justify-between gap-4 py-3"><dt className="text-slate-600">{label}</dt><dd className="font-medium">{probe(value)}</dd></div>)}</dl>
      <p className="mt-3 text-xs leading-6 text-slate-500">监听状态仅是排查线索，不能代替手机到服务器的实际连通测试。</p>
    </section>
    <section className="mt-6 rounded-2xl bg-slate-900 p-6 text-slate-100"><h2 className="font-semibold">在 ChatGPT 中使用</h2>
      <p className="mt-3 text-sm leading-7 text-slate-300">安装并连接「Mio Core 控制中心」插件后，在新聊天里选择它，询问“查看清理计划和最近清理结果”或“检查服务器状态”。</p>
      <p className="mt-3 text-xs leading-6 text-slate-400">服务器修改通过现有审批流程执行。</p>
    </section>
    <footer className="mt-8 text-xs leading-6 text-slate-400">Mio Core · 私有云端入口 · 采样数据不等于实时状态</footer>
  </main>;
}
