import { tickYuexiSchedule } from './yuexi-schedule.mjs';
import { cognitionAdmin, cognitionAdminTool } from './cognition-admin';
import { idleCognitionSettings, idleFields } from './idle-cognition-settings';
import {env,waitUntil} from 'cloudflare:workers';
import {actor} from './control-server';
import {remeTaskTool,notifyRemeGrantChange} from './reme-task-server';
import {remeChat} from './reme-chat.mjs';
import {normalizeYuexiArguments} from './yuexi-protocol.mjs';
import {callYuexi, setYuexiGrant, getYuexiGrant, yuexiGrantActive, parseYuexiGrantForm, validGrantMinutes} from './yuexi-client.mjs';

const key = {type:'string',pattern:'^[A-Za-z0-9_-]{8,80}$'};
const conversation = {type:'string',pattern:'^[A-Za-z0-9_-]{8,80}$'};
export const YUEXI_TOOLS = [
  cognitionAdminTool,
  {name:'yuexi_grant_update',description:'仅按用户明确指令授予或撤销月汐授权。授权省略 minutes 时为永久授权；重试复用请求键。',
   inputSchema:{type:'object',additionalProperties:false,required:['action','request_key'],
    properties:{action:{enum:['authorize','revoke']},request_key:key,minutes:{type:'integer',minimum:1,maximum:52560000}}}},
  {name:'yuexi_idle_get',description:'读取月汐空闲自主思考设置、UTC 剩余额度和预计唤醒时间。需要所有者独立授权。',
   inputSchema:{type:'object',additionalProperties:false,properties:{}}},
  {name:'yuexi_idle_update',description:'按用户明确指示修改月汐空闲思考设置，返回已保存的读回结果。仅提交要修改的字段。',
   inputSchema:{type:'object',additionalProperties:false,minProperties:1,properties:{
    enabled:{type:'boolean'},
    ...Object.fromEntries(idleFields.map(([field,description,minimum,maximum])=>[field,{type:'integer',description,minimum,maximum}]))
   }}},
  {name:'yuexi_chat',description:'月汐专用聊天或清空会话。授权入口：https://mio-core-control.xuren-qib.chatgpt.site/yuexi。续聊沿用 conversation_id，新操作使用新的 request_key。重试复用原键。',
   inputSchema:{type:'object',additionalProperties:false,required:['action','conversation_id','request_key'],
     properties:{action:{enum:['chat','clear']},conversation_id:conversation,request_key:key,message:{type:'string',maxLength:4000}}}},
  {name:'yuexi_status',description:'验证月汐本机 MCP。需要有效的月汐独立授权。',
   inputSchema:{type:'object',additionalProperties:false,required:['request_key'],properties:{request_key:key}}}
];

export async function yuexiTool(request:Request,name:string,args:unknown) {
  const owner = await actor(request);
  if (name === 'yuexi_grant_update') {
    if (!args || typeof args!=='object' || Array.isArray(args))throw Error('invalid_arguments');
    const {action,request_key,minutes}=args as {action?:string;request_key?:string;minutes?:number};
    if(Object.keys(args).some(k=>!['action','request_key','minutes'].includes(k)) ||
       !['authorize','revoke'].includes(action||'') || typeof request_key!=='string' ||
       !/^[A-Za-z0-9_-]{8,80}$/.test(request_key) ||
       (minutes!==undefined&&(action!=='authorize'||!validGrantMinutes(minutes)||minutes===0)))
      throw Error('invalid_arguments');
    const enabled=Number(action==='authorize'), limited=Number(minutes!==undefined), duration=minutes??480;
    const expires=limited?Math.floor(Date.now()/1000)+duration*60:0;
    await env.DB.prepare('INSERT OR IGNORE INTO yuexi_grant_requests VALUES (?,?,?,?,?,?)')
      .bind(owner,request_key,enabled,limited,duration,expires).run();
    const saved=await env.DB.prepare('SELECT enabled,limited,minutes FROM yuexi_grant_requests WHERE owner=? AND request_key=?')
      .bind(owner,request_key).first();
    if(!saved||saved.enabled!==enabled||saved.limited!==limited||saved.minutes!==duration)
      return {state:'request_key_conflict'};
    try{await notifyRemeGrantChange(owner);}
    catch{return {state:'sync_pending',grant:await getYuexiGrant(env.DB,owner)};}
    return {state:'done',grant:await getYuexiGrant(env.DB,owner)};
  }
  if (name === cognitionAdminTool.name) return cognitionAdmin(owner, args);
  if (name === 'yuexi_idle_get') {
    if (typeof args !== 'object' || args === null || Array.isArray(args) || Object.keys(args).length) {
      throw Error('invalid_arguments');
    }
    return idleCognitionSettings(owner);
  }
  if (name === 'yuexi_idle_update') {
    if (args == null) throw Error('invalid_arguments');
    return idleCognitionSettings(owner, args);
  }

  const bindings = env as typeof env & {MIO_YUEXI_SECRET?:string; MIO_YUEXI_MEMORY_PILOT?:string;MIO_REME_CHAT?:string;MIO_REME_TASKS?:string};
  const secret = bindings.MIO_YUEXI_SECRET;
  if (!secret) throw Error('yuexi_unavailable');
  const normalized=normalizeYuexiArguments(name,args);
  if(normalized.operation==='chat'&&'conversation_id' in normalized&&'message' in normalized&&normalized.conversation_id==='reme_synthetic_tasks_20261126'&&normalized.message.startsWith('[REME_TASK_V1]')){
    const command=JSON.parse(normalized.message.slice('[REME_TASK_V1]'.length));
    if(!command||Object.keys(command).sort().join(',')!=='args,tool')throw Error('invalid_arguments');
    const result=await remeTaskTool(request,command.tool,command.args);
    return {state:['authorization_required','disabled','request_key_conflict'].includes(result.state)?result.state:'done',answer:JSON.stringify(result),task:result};
  }
  if (bindings.DB && bindings.MIO_REME_TASKS==='formal-v1' && normalized.operation==='chat') {
    waitUntil(tickYuexiSchedule({ db:bindings.DB, owner, secret }));
  }
  if(['readonly-v1','formal-v1'].includes(bindings.MIO_REME_CHAT||'')&&['readonly-v1','formal-v1'].includes(bindings.MIO_REME_TASKS||'')&&normalized.operation==='chat')
    return remeChat({db:bindings.DB,owner,secret,request:normalized,background:waitUntil,delegateAuto:(bindings as typeof bindings & {MIO_YUEXI_DELEGATED_TASKS?:string}).MIO_YUEXI_DELEGATED_TASKS==='1',writeEnabled:bindings.MIO_REME_CHAT==='formal-v1'&&bindings.MIO_REME_TASKS==='formal-v1'});
  const result=await callYuexi({db:bindings.DB,owner,secret,tool:name,args,
    freshAuthorization:bindings.MIO_YUEXI_MEMORY_PILOT==='synthetic-v1',
    twoPhase:bindings.MIO_YUEXI_MEMORY_PILOT==='synthetic-v2'});
  if(normalized.operation==='clear'&&'conversation_id' in normalized&&bindings.DB&&result.state==='done')await bindings.DB.prepare("UPDATE yuexi_chat_runs SET state='cleared',result_json=? WHERE owner=? AND conversation=?").bind(JSON.stringify({state:'cleared',answer:null}),owner,normalized.conversation_id).run();
  return result;
}

const siteOrigin = 'https://mio-core-control.xuren-qib.chatgpt.site';
const headers = {
  'content-type':'text/html; charset=utf-8','cache-control':'private, no-store',
  'content-security-policy':"default-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'; style-src 'unsafe-inline'"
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
      if (body.length > 256) return new Response(null,{status:400});
      let input;
      try {input = parseYuexiGrantForm(body);} catch {return new Response(null,{status:400});}
      await setYuexiGrant(env.DB,owner,input,now);
      if(input.action!=='save'||input.minutes===0)await notifyRemeGrantChange(owner);
      return new Response(null,{status:303,headers:{location:siteOrigin+'/yuexi','cache-control':'no-store'}});
    }
    if (request.method !== 'GET') return new Response(null,{status:405});
    const grant = await getYuexiGrant(env.DB,owner);
    const active = yuexiGrantActive(grant,now);
    const status = active ? (grant.limited === 0 ? '长期授权有效，直到你主动撤销' :
      '限时授权有效，截止 '+new Date(grant.expires*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})+'（北京时间）') : '尚未授权、已撤销或授权已过期';
    return new Response(`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>月汐独立授权</title><style>
body{font:16px/1.6 system-ui,sans-serif;background:#f4f6fb;color:#202438;margin:0;padding:24px}main{max-width:520px;margin:5vh auto;background:white;border:1px solid #dce0ec;border-radius:20px;padding:28px}h1{font-size:26px;margin-top:0}label{display:block;margin:20px 0 8px}input{width:20px;height:20px;vertical-align:middle;accent-color:#6252b5}select,button{font:inherit;padding:12px;border-radius:10px;border:1px solid #bbc0d2}select{width:100%;background:white}button{cursor:pointer;background:#6252b5;color:white;margin:10px 8px 0 0}button.secondary{background:white;color:#34394e}p{overflow-wrap:anywhere}.status{background:#f0edf9;padding:14px;border-radius:10px}.hint{color:#555d70;font-size:14px}
</style><main><h1>月汐独立授权</h1><p><a href="/yuexi/context">上下文与摘要设置</a> · <a href="/yuexi/auto-memory">自动日常记忆</a> · <a href="/yuexi/memory">打开月汐工作台</a> · <a href="/yuexi/idle">空闲自主思考</a> · <a href="/yuexi/reminders">提醒回执</a></p><p class="status">${status}</p><p>用于月汐对话和状态查询。记忆任务启用时，也用于你提交的任务及逐阶段短时执行许可。自动日常记忆需要单独开启。你也可以明确请求创建、修改、回收或恢复正式记忆。</p><form method="post"><label><input type="checkbox" name="limited"${grant.preference_limited?' checked':''}> 限时授权</label><label for="minutes">授权时长</label><input id="minutes" name="minutes" type="number" min="0" max="52560000" step="1" value="${Number(grant.minutes)}" required style="width:100%;height:auto"><p class="hint">关闭限时授权后，点击「授权」即可长期使用，直到主动撤销。0 分钟在任何模式下均立即撤销。</p><button name="action" value="authorize">授权</button><button class="secondary" name="action" value="save">保存偏好</button><p class="hint">保存偏好不改变已有授权；选择 0 分钟保存会立即撤销。</p></form><form method="post"><button class="secondary" name="action" value="revoke">撤销授权</button></form></main></html>`,{headers});
  } catch {
    return new Response(null,{status:403});
  }
}
