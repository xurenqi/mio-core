import {headers} from 'next/headers';
import {env} from 'cloudflare:workers';
import {actor} from '../../lib/control-server';
import {list} from '../../lib/starport.mjs';
export const dynamic='force-dynamic';
export default async function Starport({searchParams}:{searchParams:Promise<{cursor?:string}>}){
  try{await actor(new Request('https://app.local/starport',{headers:await headers()}));}catch{return <main className="mx-auto max-w-4xl p-8"><h1>星港</h1><p>请以所有者身份登录后查看。</p><a href="/signin-with-chatgpt?return_to=%2Fstarport">登录</a></main>;}
  const {cursor}=await searchParams;
  const page=await list(env.BUCKET,cursor&&cursor.length<=2048?cursor:undefined);
  return <main className="mx-auto min-h-screen max-w-4xl px-5 py-9 sm:px-10">
    <a href="/" className="text-sm text-slate-500">← 控制中心</a>
    <h1 className="mt-6 text-3xl font-semibold">星港 · 文件下载</h1>
    <p className="mt-3 text-sm text-slate-600">下载已上传的项目归档。下载不会安装或执行文件。</p>
    {!page.configured?<p className="mt-8">下载存储尚未配置。</p>:page.items.length===0?<p className="mt-8">暂无已上传的归档。</p>:<ul className="mt-8 space-y-4">{page.items.map((item:{id:string,bytes:number})=><li key={item.id} className="rounded-2xl border p-5">
      <a href={'/api/downloads/'+item.id} className="font-medium text-emerald-700">下载 ZIP · {(item.bytes/1024/1024).toFixed(2)} MiB</a>
      <p className="mt-2 break-all text-xs text-slate-500">SHA256：{item.id}</p>
    </li>)}</ul>}
    {page.cursor&&<a className="mt-6 inline-block" href={'/starport?cursor='+encodeURIComponent(page.cursor)}>下一页 →</a>}
  </main>;
}
