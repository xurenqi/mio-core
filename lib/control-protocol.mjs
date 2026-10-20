const encoder = new TextEncoder();
export const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
export const hex = /^[0-9a-f]{64}$/;
export function exact(v, keys) {
  if (!v || typeof v !== 'object' || Array.isArray(v) || Object.keys(v).length !== keys.length || Object.keys(v).some(k => !keys.includes(k))) throw Error('invalid_schema');
}
export function text(v, max, nonempty = true) {
  if (typeof v !== 'string' || (nonempty && !v.length) || encoder.encode(v).length > max || /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/u.test(v) || v.includes('\0')) throw Error('invalid_text');
  return v;
}
function path(v) {text(v,1024); if (!v.startsWith('/') || /[\x00-\x1f\x7f]/.test(v)) throw Error('invalid_path'); return v;}
function integer(v, min, max) {if (!Number.isInteger(v) || v < min || v > max) throw Error('invalid_integer'); return v;}
export function canonical(v) {
  if (Array.isArray(v)) return '['+v.map(canonical).join(',')+']';
  if (v && typeof v === 'object') return '{'+Object.keys(v).sort().map(k=>JSON.stringify(k)+':'+canonical(v[k])).join(',')+'}';
  return JSON.stringify(v);
}
export async function sha(v) {return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',encoder.encode(v))),b=>b.toString(16).padStart(2,'0')).join('');}
export async function sign(secret, value) {
  if (typeof secret !== 'string' || secret.length < 32) throw Error('control_not_configured');
  const key = await crypto.subtle.importKey('raw',encoder.encode(secret),{name:'HMAC',hash:'SHA-256'},false,['sign']);
  return Array.from(new Uint8Array(await crypto.subtle.sign('HMAC',key,encoder.encode(value))),b=>b.toString(16).padStart(2,'0')).join('');
}
export async function verify(secret, value, signature) {
  if (!hex.test(signature || '') || typeof secret !== 'string' || secret.length < 32) return false;
  const key = await crypto.subtle.importKey('raw',encoder.encode(secret),{name:'HMAC',hash:'SHA-256'},false,['verify']);
  return crypto.subtle.verify('HMAC',key,Uint8Array.from(signature.match(/../g),b=>parseInt(b,16)),encoder.encode(value));
}
const properties = {
  request_key:{type:'string',pattern:'^[A-Za-z0-9_-]{16,80}$',description:'每个用户操作生成唯一键，重试必须复用。'},
  as_root:{type:'boolean',default:false,description:'仅当该操作明确需要并获授权时设为 true。默认 admin，无 sudo 提权。'},
  path:{type:'string',maxLength:1024,description:'服务器绝对文件路径。'},
};
function tool(name,description,fields,required,destructive) {return {name,description,inputSchema:{type:'object',properties:fields,required,additionalProperties:false},annotations:{readOnlyHint:false,destructiveHint:destructive,idempotentHint:true,openWorldHint:false}};}
export const CONTROL_TOOLS = [
  tool('execute_server_command','在 Ubuntu 云服务器执行已获用户授权的命令，默认 admin。会排队，返回 job_id 后必须查询执行结果；不要把排队当成功。执行前说明命令与影响；代理/DNS/客户端配置变更必须有明确授权。',{request_key:properties.request_key,as_root:properties.as_root,command:{type:'string',maxLength:8192},cwd:{type:'string',default:'/home/admin'},timeout_seconds:{type:'integer',minimum:1,maximum:120,default:30}},['request_key','command'],true),
  tool('read_server_file','读取服务器普通文件，返回内容、完整文件 SHA256 和截断标记。可能包含私密内容，按用户请求读取。读取也通过队列执行。',{...properties,max_bytes:{type:'integer',minimum:1,maximum:32768,default:32768}},['request_key','path'],false),
  tool('write_server_file','原子写入服务器文本文件并备份旧文件。先读取并使用完整文件 SHA256 防止覆盖并发修改；创建新文件用 absent。读取截断时不可盲目覆盖整文件。',{...properties,content:{type:'string',maxLength:32768},expected_sha256:{type:'string',description:'上次读取的完整 SHA256，或新文件 absent。'},mode:{type:'string',enum:['0600','0644'],default:'0600'}},['request_key','path','content','expected_sha256'],true),
  {name:'get_server_job_result',description:'获取当前用户提交的服务器操作真实结果。pending/leased 均未确认完成；uncertain 不得自动重试执行。',inputSchema:{type:'object',properties:{job_id:{type:'string',format:'uuid'}},required:['job_id'],additionalProperties:false},annotations:{readOnlyHint:true,destructiveHint:false,idempotentHint:true,openWorldHint:false}},
];
// Tokens never enter job payloads, command strings, or deduplication hashes.
for(const t of CONTROL_TOOLS){
  t.inputSchema.properties.access_token={type:'string',pattern:'^[a-f0-9]{64}$',description:'先 get_server_rules 阅读，再 accept_server_rules 明确同意获得的一小时会话令牌。不可分享或在回复复述。'};
  t.inputSchema.required.push('access_token');
  if(t.name!=='get_server_job_result')t.inputSchema.properties.approval_description={type:'string',description:'需要审批时必填中文说明，格式：内容：具体操作；目的：为什么操作；影响：会改哪些文件或服务、是否重启、风险。不得只贴命令，不含凭据，最多 2048 UTF-8 字节。'};
  t.description='须先阅读并接受当前服务器规则，携带有效 access_token。'+t.description;
  if(t.name!=='get_server_job_result')t.description+=' 修改、提权或不在固定只读清单中的命令必须等待所有者在控制中心 /approvals 批准；AI 不得自行操作批准按钮。';
}
export function normalize(name,args) {
  const t = CONTROL_TOOLS.find(t=>t.name===name);
  if(t&&(!args||!hex.test(args.access_token||'')))throw Error('rules_acceptance_required');
  if (!t || !args || typeof args!=='object' || Array.isArray(args) || Object.keys(args).some(k=>!(k in t.inputSchema.properties)) || t.inputSchema.required.some(k=>!(k in args))) throw Error('invalid_arguments');
  if (name === 'get_server_job_result') {if (!uuid.test(args.job_id)) throw Error('invalid_job'); return {job_id:args.job_id,access_token:args.access_token};}
  if (!/^[A-Za-z0-9_-]{16,80}$/.test(args.request_key)) throw Error('invalid_request_key');
  const as_root = args.as_root ?? false;
  if (typeof as_root !== 'boolean') throw Error('invalid_root');
  let operation, payload;
  if (name==='execute_server_command') {operation='exec'; payload={command:text(args.command,8192),cwd:path(args.cwd??'/home/admin'),timeout_seconds:integer(args.timeout_seconds??30,1,120),as_root};}
  else if (name==='read_server_file') {operation='read_file';payload={path:path(args.path),max_bytes:integer(args.max_bytes??32768,1,32768),as_root};}
  else {operation='write_file'; if (args.expected_sha256 !== 'absent' && !hex.test(args.expected_sha256)) throw Error('invalid_hash'); const mode=args.mode??'0600';if(!['0600','0644'].includes(mode))throw Error('invalid_mode');payload={path:path(args.path),content:text(args.content,32768,false),expected_sha256:args.expected_sha256,mode,as_root};}
  return {operation,payload,request_key:args.request_key,access_token:args.access_token,approval_description:args.approval_description};
}
export function validateResult(r) {
  exact(r,['status','exit_code','stdout','stderr','truncated','started_at','finished_at','data']);
  if (!['succeeded','failed','timed_out','rejected','uncertain'].includes(r.status) || (r.exit_code!==null && !Number.isInteger(r.exit_code)) || typeof r.truncated!=='boolean') throw Error('invalid_result');
  text(r.stdout,32768,false);text(r.stderr,32768,false);
  if (encoder.encode(r.stdout+r.stderr).length>32768) throw Error('result_too_large');
  integer(r.started_at,0,1e11);integer(r.finished_at,r.started_at,1e11);
  if (r.data!==null && (typeof r.data!=='object'||Array.isArray(r.data))) throw Error('invalid_data');
  if (encoder.encode(JSON.stringify(r)).length>262144) throw Error('result_too_large');
}
