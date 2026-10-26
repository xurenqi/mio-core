export const SERVER_ID='tencent-43.142.144.10';
export const READ_COMMANDS=new Set(['uptime','id','whoami','date -Is','free -m','df -h /','systemctl is-active memory-core.service','systemctl is-active cloudflared.service']);
export const TENCENT_TOOLS=[
 {name:'get_tencent_server_status',description:'查询腾讯云 4GB Ubuntu 43.142.144.10 的最近状态快照，含采集时间和过期标记。与 singapore-cloud 不同。',inputSchema:{type:'object',properties:{},additionalProperties:false},annotations:{readOnlyHint:true}},
 {name:'execute_tencent_server_command',description:'仅在用户授权范围内管理腾讯云 ubuntu@43.142.144.10。默认 ubuntu；需要管理员才设 as_root。先向用户说明内容、目的、影响。固定只读命令直接排队，其他命令须用户本人打开返回的 approval_url 批准，AI 不得代点。禁止读取或输出密钥、密码、令牌。返回 job_id 后必须查询实际结果，排队不等于成功；uncertain 不自动重试。修改后核验并记录变更。',inputSchema:{type:'object',properties:{command:{type:'string',maxLength:8192},as_root:{type:'boolean',default:false},request_key:{type:'string',pattern:'^[A-Za-z0-9_-]{16,80}$'},approval_description:{type:'string',description:'内容：具体操作；目的：为什么；影响：文件、服务和风险。'}},required:['command','request_key'],additionalProperties:false},annotations:{readOnlyHint:false,destructiveHint:true,idempotentHint:true}},
 {name:'get_tencent_server_job_result',description:'查询当前用户在腾讯云 43.142.144.10 的任务实际结果。pending/leased 不算成功，uncertain 不自动重试。',inputSchema:{type:'object',properties:{job_id:{type:'string',format:'uuid'}},required:['job_id'],additionalProperties:false},annotations:{readOnlyHint:true}}
];
export function tencentArgs(name,args){
 const t=TENCENT_TOOLS.find(t=>t.name===name);
 if(!t||!args||typeof args!=='object'||Array.isArray(args)||Object.keys(args).some(k=>!(k in t.inputSchema.properties))||(t.inputSchema.required||[]).some(k=>!(k in args)))throw Error('invalid_arguments');
 if(name==='get_tencent_server_status')return {};
 if(name==='get_tencent_server_job_result'){
  if(!/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(args.job_id))throw Error('invalid_job');return {job_id:args.job_id};
 }
 if(typeof args.command!=='string'||!args.command.trim()||new TextEncoder().encode(args.command).length>8192||args.command.includes('\0')||!/^\w[\w-]{15,79}$/.test(args.request_key)||('as_root' in args&&typeof args.as_root!=='boolean'))throw Error('invalid_arguments');
 const payload={command:args.command,as_root:args.as_root??false,timeout_seconds:90};
 return {payload,request_key:args.request_key,needsApproval:payload.as_root||!READ_COMMANDS.has(payload.command),description:args.approval_description??null};
}
