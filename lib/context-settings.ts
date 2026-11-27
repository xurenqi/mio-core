import {env} from 'cloudflare:workers';
import {actor} from './control-server';
import {remeExchange} from './reme-transport.mjs';
const origin='https://mio-core-control.xuren-qib.chatgpt.site';
export async function contextSettings(owner:string,settings:unknown=null){
 const b=env as typeof env & {MIO_YUEXI_SECRET?:string};
 const g=await b.DB!.prepare('SELECT enabled,limited,expires,revision FROM yuexi_grants WHERE owner=?').bind(owner).first<{enabled:number;limited:number;expires:number;revision:number}>();
 const now=Date.now()/1000;
 if(!g||g.enabled!==1||(g.limited!==0&&g.expires<=now))return {state:'authorization_required',settings:null};
 const r=await remeExchange({owner,secret:b.MIO_YUEXI_SECRET,phase:'context_settings',payload:{settings},grant:{epoch:g.revision+1,active:true,expires:Math.min(now+5,g.limited===0?now+5:g.expires)}});
 return r;
}
const esc=(s:unknown)=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
export async function contextSettingsPage(request:Request){
 const headers={'content-type':'text/html; charset=utf-8','cache-control':'private, no-store','referrer-policy':'same-origin','content-security-policy':"default-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'; style-src 'unsafe-inline'"};
 try{
  const owner=await actor(request);
  if(request.method==='POST'){
   if(request.headers.get('origin')!==origin)return new Response('请从控制中心的上下文设置页提交。',{status:403,headers});
   if(request.headers.get('content-type')?.split(';')[0]!=='application/x-www-form-urlencoded')return new Response('表单格式无效。',{status:415,headers});
   const body=await request.text();if(body.length>4000)return new Response('输入过长',{status:400,headers});
   const form=new URLSearchParams(body),keys=[...form.keys()];
   if(new Set(keys).size!==keys.length||keys.some(k=>!['glm_enabled','model','api_key','budget','clear_key'].includes(k)))return new Response('表单无效',{status:400,headers});
   const r=await contextSettings(owner,{glm_enabled:form.get('glm_enabled')==='on',model:form.get('model')||'',api_key:form.get('api_key')||'',budget:Number(form.get('budget')),clear_key:form.get('clear_key')==='on'});
   if(r.state!=='done')return new Response('需要有效的月汐独立授权',{status:403,headers});
   return new Response(null,{status:303,headers:{location:origin+'/yuexi/context','cache-control':'no-store'}});
  }
  if(request.method!=='GET')return new Response(null,{status:405,headers});
  const r=await contextSettings(owner);if(r.state!=='done')return new Response('<a href="/yuexi">请先完成月汐独立授权</a>',{status:403,headers});
  const c=r.settings;
  return new Response(`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>月汐上下文设置</title><style>body{font:16px/1.6 system-ui;background:#f4f6fb;color:#202438;padding:24px;margin:0}main{max-width:560px;background:white;padding:28px;border-radius:20px;margin:auto}label{display:block;margin:18px 0 8px}input,select,button{font:inherit;padding:10px;border:1px solid #bbc0d2;border-radius:10px}input[type=text],input[type=password],select{box-sizing:border-box;width:100%}button{margin-top:22px;background:#6252b5;color:white}.hint{color:#555d70;font-size:14px}</style><main><a href="/yuexi">返回月汐授权</a><h1>上下文与摘要</h1><p><a href="/yuexi/models">配置主推理、记忆审核及压缩模型</a></p><p>仅达到预算时压缩会话；原文保留。核心规则和身份配置独立保存，不受摘要修改。</p><p>GLM：${c.glm_enabled?'已启用':'关闭'}；密钥：${c.configured?'已配置（不显示）':'未配置'}。默认摘要复用现有 DeepSeek，不为每轮增加摘要调用。</p><form method="post"><label for="budget">上下文预算</label><select id="budget" name="budget">${[[1024,'紧凑'],[2048,'标准'],[4096,'宽裕']].map(([v,n])=>`<option value="${v}"${c.budget===v?' selected':''}>${n}</option>`).join('')}</select><label><input type="checkbox" name="glm_enabled"${c.glm_enabled?' checked':''}> 使用独立 GLM 摘要子代理</label><p class="hint">未配置密钥和模型时不可启用。仅摘要，不提供工具、记忆写入或任意网址访问。</p><label for="model">GLM 模型名称</label><input id="model" name="model" value="${esc(c.model)}" maxlength="100" autocomplete="off"><label for="api_key">GLM API 密钥</label><input id="api_key" name="api_key" type="password" maxlength="512" autocomplete="new-password"><p class="hint">留空保留已保存密钥；密钥不会显示在页面或回复中。服务地址固定为智谱官方入口。</p><label><input type="checkbox" name="clear_key"> 删除已保存的 GLM 密钥</label><button>保存设置</button></form></main></html>`,{headers});
 }catch{return new Response('配置无效或服务暂不可用；未显示任何密钥。',{status:400,headers});}
}
