import {headers} from 'next/headers';
import {requireChatGPTUser} from '../chatgpt-auth';
import {tencentApprovalView,tencentTool,tencentTemporaryView} from '../../lib/tencent-server';
export const dynamic='force-dynamic';
export default async function Tencent(){
 await requireChatGPTUser('/tencent');
 const request=new Request('https://mio-core-control.bushymoose16.chatgpt.site/tencent',{headers:await headers()});
 let jobs:any[]=[],status:any,grant:any;
 try{jobs=await tencentApprovalView(request);status=await tencentTool(request,'get_tencent_server_status',{});grant=await tencentTemporaryView(request);}catch{return <main className="p-8">需要控制中心所有者登录，或稍后重试。</main>;}
 return <main className="mx-auto max-w-3xl px-5 py-10 text-slate-800">
  <a href="/">← 控制中心</a><h1 className="mt-6 text-3xl font-semibold">腾讯云服务器</h1>
  <p className="mt-3">43.142.144.10 · Ubuntu · 4GB</p>
  <p className="mt-3">{status.stale?'连接尚未就绪或状态已过期':'已连接'}{status.snapshot?' · 采集时间：'+new Date(status.snapshot.collected_at*1000).toLocaleString('zh-CN',{timeZone:'Asia/Singapore'}):''}</p>
  <section className="mt-8 rounded-2xl border border-sky-200 bg-sky-50 p-5">
   <h2 className="font-semibold">临时授权 · {grant.temporary?'已开启':'已关闭'}</h2>
   <p className="mt-3 text-sm leading-7">在你选择的时间内，腾讯云插件操作免逐项审批，包含明确请求的 root 管理员操作。不会自动批准已有申请。</p>
   {grant.temporary&&<p className="mt-3 text-sm font-semibold">到期：{new Date(grant.temporary.expires_at*1000).toLocaleString('zh-CN',{timeZone:'Asia/Singapore'})}（新加坡时间）</p>}
   <form action="/api/tencent/temporary" method="post" className="mt-4 space-y-4">
    <input type="hidden" name="csrf" value={grant.csrf}/><input type="hidden" name="csrf_expires" value={grant.csrf_expires}/><input type="hidden" name="version" value={grant.version}/>
    {!grant.temporary&&<><label className="block text-sm">授权时长（1–1440 分钟）<input type="number" name="minutes" min="1" max="1440" step="1" defaultValue="30" required className="ml-3 w-24 rounded border bg-white p-2"/></label><label className="block text-sm leading-7"><input type="checkbox" name="confirm_all" value="yes" required className="mr-2"/>我同意在上述时长内免逐项审批，包含管理员操作。</label></>}
    <button name="decision" value={grant.temporary?'disable':'enable'} className="rounded-lg bg-slate-900 px-4 py-2 text-sm text-white">{grant.temporary?'立即关闭临时授权':'开启临时授权'}</button>
   </form>
   <p className="mt-4 text-xs leading-6 text-slate-600">仅你本人开启或关闭，AI 不得代点。到期或关闭后，未领取任务失效，恢复逐项审批；已运行任务正常结束。规则更新使授权失效。此范围只覆盖插件入口；root 修改可能持续生效，独立 SSH 与部署权限仍需另行管理。</p>
  </section>
  <h2 className="mt-10 text-xl font-semibold">修改审批</h2>
  <p className="mt-3 text-sm leading-7 text-slate-600">请核对操作内容和影响后批准。临时授权关闭时，新修改需逐项审批。</p>
  {!jobs.length&&<p className="mt-6 rounded-2xl border border-slate-200 bg-white p-6">暂无待审批修改。</p>}
  {jobs.map(j=><section key={j.job_id} className="my-6 rounded-xl border p-5">
   <h2 className="font-semibold">执行身份：{j.payload.as_root?'root（管理员）':'ubuntu'}</h2>
   <p className="mt-3 whitespace-pre-wrap">{j.description}</p><pre className="my-4 whitespace-pre-wrap break-all rounded bg-slate-100 p-4">{j.payload.command}</pre>
   <form action="/api/tencent/approve" method="post" className="flex gap-4">
    <input type="hidden" name="job_id" value={j.job_id}/><input type="hidden" name="csrf" value={j.csrf}/><input type="hidden" name="csrf_expires" value={j.csrf_expires}/>
    <button name="decision" value="approve" className="rounded bg-slate-900 px-4 py-2 text-white">批准执行</button><button name="decision" value="reject" className="rounded border px-4 py-2">拒绝</button>
   </form>
  </section>)}
 </main>;
}
