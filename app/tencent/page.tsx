import {headers} from 'next/headers';
import {requireChatGPTUser} from '../chatgpt-auth';
import {tencentApprovalView,tencentTool,tencentRecent} from '../../lib/tencent-server';
export const dynamic='force-dynamic';
export default async function Tencent(){
 await requireChatGPTUser('/tencent');
 const request=new Request('https://mio-core-control.bushymoose16.chatgpt.site/tencent',{headers:await headers()});
 let jobs:any[]=[],recent:any[]=[],status:any;
 try{jobs=await tencentApprovalView(request);status=await tencentTool(request,'get_tencent_server_status',{});recent=await tencentRecent(request);}catch{return <main className="p-8">需要控制中心所有者登录，或稍后重试。</main>;}
 return <main className="mx-auto max-w-3xl px-5 py-10 text-slate-800">
  <a href="/">← 控制中心</a><h1 className="mt-6 text-3xl font-semibold">腾讯云服务器</h1>
  <p className="mt-3">43.142.144.10 · Ubuntu · 4GB</p>
  <p className="mt-3">{status.stale?'连接尚未就绪或状态已过期':'已连接'}{status.snapshot?' · 采集时间：'+new Date(status.snapshot.collected_at*1000).toLocaleString('zh-CN',{timeZone:'Asia/Singapore'}):''}</p>
  {status.connection_mode==='reverse-status'&&<p className="mt-3">控制中心主动连接 · 当前只读。命令管理尚未接通。</p>}
  {status.connection_mode==='reverse-control'&&<p className="mt-3">控制中心主动连接 · 普通命令以 ubuntu 执行，修改与管理员操作逐项审批。</p>}
  {status.connection_error&&<p className="mt-3 text-sm text-amber-800">本次连接未成功：{status.connection_error}。未执行管理命令。</p>}
  <p className="mt-5 leading-7">这里仅管理腾讯云服务器。请核对具体命令及影响后批准，AI 不得代你操作批准按钮。普通命令以 ubuntu 执行，管理员权限会明确标示。未批准的操作不会执行。</p>
  <a href="/tencent" className="my-6 inline-block rounded border p-3">刷新状态与申请</a>
  {status.connection_mode==='reverse-control'&&<form action="/api/tencent/check" method="post" className="mb-6"><p className="mb-3 text-sm">只读自检执行 id，核对连接与执行身份，不修改服务器。</p><button className="rounded border px-4 py-3">运行只读连接自检</button></form>}
  {!jobs.length&&<p>暂无待批准操作。</p>}
  {jobs.map(j=><section key={j.job_id} className="my-6 rounded-xl border p-5">
   <h2 className="font-semibold">执行身份：{j.payload.as_root?'root（管理员）':'ubuntu'}</h2>
   <p className="mt-3 whitespace-pre-wrap">{j.description}</p><pre className="my-4 whitespace-pre-wrap break-all rounded bg-slate-100 p-4">{j.payload.command}</pre>
   <form action="/api/tencent/approve" method="post" className="flex gap-4">
    <input type="hidden" name="job_id" value={j.job_id}/><input type="hidden" name="csrf" value={j.csrf}/><input type="hidden" name="csrf_expires" value={j.csrf_expires}/>
    <button name="decision" value="approve" className="rounded bg-slate-900 px-4 py-2 text-white">批准执行</button><button name="decision" value="reject" className="rounded border px-4 py-2">拒绝</button>
   </form>
  </section>)}
  <h2 className="mt-8 text-xl font-semibold">最近任务</h2>
  {!recent.length&&<p className="mt-4">暂无任务。</p>}
  {recent.map(j=><section key={j.job_id} className="my-4 rounded-xl border p-4">
   <p>{({awaiting_approval:'等待批准',pending:'等待提交',leased:'执行中，刷新查看结果',succeeded:'执行成功',failed:'执行失败',timed_out:'执行超时',uncertain:'结果不确定，请勿重复执行',rejected:'已拒绝',expired:'已过期'} as Record<string,string>)[j.status]??j.status} · {j.payload.as_root?'root':'ubuntu'}</p>
   <pre className="mt-3 whitespace-pre-wrap break-all text-sm">{j.payload.command}</pre>
   {j.result&&<><pre className="mt-3 whitespace-pre-wrap break-all rounded bg-slate-100 p-3 text-xs">{j.result.stdout}{j.result.stderr}</pre><p className="mt-2 text-xs">退出码：{j.result.exit_code??'未知'}{j.result.truncated?' · 输出已截断':''}</p></>}
  </section>)}
 </main>;
}
