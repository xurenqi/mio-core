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
      <ul className="mt-4 space-y-3 text-xs">{view.history.map((item:any,i:number)=><li key={i} className="break-all border-t pt-3">{new Date(item.at*1000).toLocaleString('zh-CN',{timeZone:'Asia/Singapore'})} · {({approval_requested:'等待你的批准',owner_approved:'你已批准',owner_approved_exception:'你已批准本次例外',owner_rejected:'你已拒绝',documentation_required:'修改结束，待核对文档',receipt_check_failed:'回执检查未通过',receipt_checked:'已检查回执',uncertain:'执行结果不确定',read_check_queued:'只读检查已排队'} as Record<string,string>)[item.event]??'检查记录'} · {item.job_id}</li>)}</ul>
    </section>
    <p className="mt-10 text-xs leading-6 text-slate-500">AI 不得自行操作审批按钮。审批与轻量检查在云端运行，不新增服务器常驻进程。SSH 等独立通道不受这里的审批控制。</p>
  </main>;
}
