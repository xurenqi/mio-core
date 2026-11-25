import {env} from 'cloudflare:workers';
import {actor} from './control-server';
import {callYuexi, setYuexiGrant} from './yuexi-client.mjs';

const key = {type:'string',pattern:'^[A-Za-z0-9_-]{8,80}$'};
const conversation = {type:'string',pattern:'^[A-Za-z0-9_-]{8,80}$'};
export const YUEXI_TOOLS = [
  {name:'yuexi_chat',description:'月汐专用聊天或清空会话。授权入口：https://mio-core-control.xuren-qib.chatgpt.site/yuexi。续聊沿用 conversation_id，新操作使用新的 request_key。重试复用原键。',
   inputSchema:{type:'object',additionalProperties:false,required:['action','conversation_id','request_key'],
     properties:{action:{enum:['chat','clear']},conversation_id:conversation,request_key:key,message:{type:'string',maxLength:4000}}}},
  {name:'yuexi_status',description:'验证月汐本机 MCP。需要有效的月汐独立授权。',
   inputSchema:{type:'object',additionalProperties:false,required:['request_key'],properties:{request_key:key}}}
];

export async function yuexiTool(request:Request,name:string,args:unknown) {
  const owner = await actor(request);
  const bindings = env as typeof env & {MIO_YUEXI_SECRET?:string};
  const secret = bindings.MIO_YUEXI_SECRET;
  if (!secret) throw Error('yuexi_unavailable');
  return callYuexi({db:bindings.DB,owner,secret,tool:name,args});
}

const siteOrigin = 'https://mio-core-control.xuren-qib.chatgpt.site';
const headers = {
  'content-type':'text/html; charset=utf-8','cache-control':'private, no-store',
  'content-security-policy':"default-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
};

export async function yuexiAuthorization(request:Request) {
  try {
    const owner = await actor(request);
    const now = Math.floor(Date.now()/1000);
    if (request.method === 'POST') {
      if (request.headers.get('origin') !== siteOrigin) return new Response(null,{status:403});
      const type = request.headers.get('content-type')?.split(';')[0];
      if (type !== 'application/x-www-form-urlencoded') return new Response(null,{status:400});
      const body = await request.text();
      if (body !== 'action=authorize' && body !== 'action=revoke') return new Response(null,{status:400});
      await setYuexiGrant(env.DB,owner,body==='action=authorize',now);
      return new Response(null,{status:303,headers:{location:siteOrigin+'/yuexi','cache-control':'no-store'}});
    }
    const active = await env.DB.prepare('SELECT expires FROM yuexi_grants WHERE owner=? AND expires>?')
      .bind(owner,now).first<{expires:number}>();
    const status = active ? '授权有效，截止 '+new Date(active.expires*1000).toISOString() : '尚未授权或授权已过期';
    return new Response(`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>月汐授权</title><main><h1>月汐授权</h1><p>${status}</p><p>授权仅限月汐对话和状态查询，有效期 8 小时。</p><form method="post"><button name="action" value="authorize">授权 8 小时</button> <button name="action" value="revoke">撤销授权</button></form></main></html>`,{headers});
  } catch {
    return new Response(null,{status:403});
  }
}
