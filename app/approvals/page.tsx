import {headers} from 'next/headers';
import {requireChatGPTUser} from '../chatgpt-auth';
import {approvalView} from '../../lib/approval-server';
export const dynamic='force-dynamic';
export default async function Approvals(){
  await requireChatGPTUser('/approvals');
  let view;
  try{view=await approvalView(new Request('https://mio-core-control.bushymoose16.chatgpt.site/approvals',{headers:await headers()}));}
  catch{return <main className="mx-auto max-w-3xl p-8"><h1>无法读取审批列表</h1><p>需要控制中心所有者身份，或稍后重试。</p><a href="/">返回控制中心</a></main>;}
  const review=view.state&&(view.state.paused||!view.state.context_verified||!view.state.changelog_verified);
  return <main className="mx-auto max-w-3xl px-5 py-10 text-slate-800">
    <a href="/" className="text-sm text-slate-500">← 控制中心</a>
    <h1 className="mt-5 text-3xl font-semibold">修改审批</h1>
    <p className="mt-3 text-sm leading-7 text-slate-600">AI 只能提出申请。请核对具体命令、权限和文件内容，再决定是否执行。拒绝或不批准都不会启动任务。涉及整个服务器的修改也在这里由你批准。</p>
    <section className="mt-6 rounded-2xl border border-sky-200 bg-sky-50 p-5">
      <h2 className="font-semibold">临时自由授权 · {view.temporary?'已开启':'已关闭'}</h2>
      <p className="mt-2 text-sm leading-7">内容：在你选择的时间内，所有插件命令及文件操作（含 root）免逐项审批。目的：方便连续维护。影响：允许整个服务器修改，并暂时放行文档或回执检查暂停；仍记录检查结果、要求中文说明及接受规则。不会自动批准已有申请。</p>
      {view.temporary&&<p className="mt-3 text-sm font-semibold">到期：{new Date(view.temporary.expires_at*1000).toLocaleString('zh-CN',{timeZone:'Asia/Singapore'})}（新加坡时间）</p>}
      <form action="/api/temporary-authorization" method="post" className="mt-4 space-y-4">
        <input type="hidden" name="csrf" value={view.temporary_form.csrf}/><input type="hidden" name="csrf_expires" value={view.temporary_form.csrf_expires}/><input type="hidden" name="version" value={view.temporary_form.version}/>
        {!view.temporary&&<><label className="block text-sm">授权时长（1–1440 分钟）<input type="number" name="minutes" min="1" max="1440" step="1" defaultValue="30" required className="ml-3 w-24 rounded border bg-white p-2"/></label><label className="block text-sm leading-7"><input type="checkbox" name="confirm_all" value="yes" required className="mr-2"/>我同意在上述时长内放行全部操作及检查例外，包含管理员权限。</label></>}
        <button name="decision" value={view.temporary?'disable':'enable'} className="rounded-lg bg-slate-900 px-4 py-2 text-sm text-white">{view.temporary?'立即关闭临时授权':'开启临时授权'}</button>
      </form>
      <p className="mt-3 text-xs leading-6 text-slate-600">仅你本人开启或关闭，AI 不得代点。到期或关闭后，未领取任务失效，恢复逐项审批；已运行任务正常结束。规则更新使授权失效。此范围只覆盖插件入口；root 修改可能持续生效，独立 SSH 与部署权限仍需另行管理。</p>
    </section>
    {review&&<div className="mt-6 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm leading-7">上次修改的文档证据尚未补齐，或回执检查需要复核。请先让 AI 更新并核查 AI_CONTEXT.md、CHANGELOG.md；你也可以为下面某一项明确批准例外。例外不会把未通过的检查标为通过。</div>}
    <p className="my-6 text-xs text-slate-500">申请最多等待 15 分钟，批准后需在 3 分钟内领取。刷新查看新申请。</p>
    <a href="/approvals" className="rounded-lg border px-4 py-2 text-sm">刷新列表</a>
    {!view.jobs.length&&<p className="mt-10 rounded-2xl border bg-white p-6">暂无待审批修改。</p>}
    {view.jobs.map(job=><section key={job.job_id} className="mt-6 rounded-2xl border border-slate-200 bg-white p-5">
      <h2 className="font-semibold">{job.operation==='exec'?'执行命令':job.operation==='read_file'?'管理员文件读取':'修改文件'}</h2>
      <p className="mt-2 text-sm">执行身份：{job.payload.as_root?'root（管理员）':'admin'} · 申请：{new Date((job.requested_at??0)*1000).toLocaleString('zh-CN',{timeZone:'Asia/Singapore'})}</p>
      <div className={`mt-4 rounded-xl border p-4 text-sm leading-7 ${job.description_valid?'border-sky-100 bg-sky-50':'border-amber-200 bg-amber-50'}`}><h3 className="font-semibold">中文审批说明</h3><p className="mt-2 whitespace-pre-wrap break-words">{job.description_valid?job.approval_description:'此旧申请缺少合格的中文内容、目的和影响说明，不能批准。请让 AI 按新规则重新提交；也可拒绝此申请。'}</p></div>
      <pre className="mt-4 overflow-x-auto whitespace-pre-wrap break-all rounded-xl bg-slate-50 p-4 text-xs leading-6">{JSON.stringify(job.payload,null,2)}</pre>
      {job.payload.as_root&&<p className="mt-3 text-sm text-amber-800">管理员命令可能影响整个服务器，包括控制中心、代理和 DNS。请按本次实际范围核对。</p>}
      <form action="/api/approvals" method="post" className="mt-5 flex flex-wrap items-center gap-3">
        <input type="hidden" name="job_id" value={job.job_id}/><input type="hidden" name="csrf" value={job.csrf}/><input type="hidden" name="csrf_expires" value={job.csrf_expires}/>
        {review&&!job.is_doc_repair&&<label className="w-full text-sm"><input type="checkbox" name="override_checks" value="yes" className="mr-2"/>我同意本项例外执行，稍后处理检查或文档问题</label>}
        <button name="decision" value="approve" disabled={!job.description_valid} className="rounded-lg bg-slate-900 px-4 py-2 text-sm text-white disabled:cursor-not-allowed disabled:opacity-40">批准本项执行</button>
        <button name="decision" value="reject" className="rounded-lg border px-4 py-2 text-sm">拒绝</button>
      </form>
    </section>)}
    <section className="mt-10 rounded-2xl border bg-white p-5"><h2 className="font-semibold">最近检查记录</h2>
      <p className="mt-2 text-xs text-slate-500">只保留事件、任务编号和时间，不写命令内容、凭据或文件内容。原始结果需在插件中查询。</p>
      <ul className="mt-4 space-y-3 text-xs">{view.history.map((item:any,i:number)=><li key={i} className="break-all border-t pt-3">{new Date(item.at*1000).toLocaleString('zh-CN',{timeZone:'Asia/Singapore'})} · {({temporary_authorization_opened:'你已开启临时授权',temporary_authorization_closed:'你已关闭临时授权',temporary_authorization_used:'依据临时授权排队',approval_requested:'等待你的批准',owner_approved:'你已批准',owner_approved_exception:'你已批准本次例外',owner_rejected:'你已拒绝',documentation_required:'修改结束，待核对文档',receipt_check_failed:'回执检查未通过',receipt_checked:'已检查回执',uncertain:'执行结果不确定',read_check_queued:'只读检查已排队'} as Record<string,string>)[item.event]??'检查记录'} · {item.job_id}</li>)}</ul>
    </section>
    <p className="mt-10 text-xs leading-6 text-slate-500">AI 不得自行操作审批按钮。审批与轻量检查在云端运行，不新增服务器常驻进程。SSH 等独立通道不受这里的审批控制。</p>
  </main>;
}
