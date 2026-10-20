// Lightweight cloud checks only. Updated 2026-10-21 (Asia/Singapore).
export const SITE_ORIGIN='https://mio-core-control.bushymoose16.chatgpt.site';
export const DOC_PATHS=['/opt/mio-core/docs/AI_CONTEXT.md','/opt/mio-core/docs/CHANGELOG.md'];
export function validApprovalDescription(value){
  if(typeof value!=='string'||new TextEncoder().encode(value).length>2048||/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(value))return false;
  const fields=/^\s*内容[：:]([\s\S]+?)目的[：:]([\s\S]+?)影响[：:]([\s\S]+?)\s*$/.exec(value);
  return Boolean(fields&&fields.slice(1).every(s=>(s.match(/[\u3400-\u9fff]/g)||[]).length>=2)&&(fields.slice(1).join('').match(/[\u3400-\u9fff]/g)||[]).length>=12);
}
const readCommands=new Set(['true','id','id -u','whoami','pwd','uptime','uname -a','df -h /','free -m','free -h','date','systemctl is-active mio-proxy.service','systemctl is-active mio-core-control-agent.service','systemctl is-active mio-core-scheduler.timer']);
export function requiresApproval(operation,payload){
  if(payload.as_root)return true;
  if(operation==='read_file')return false;
  if(operation==='write_file')return true;
  // Exact commands only: no dynamic shell syntax or user-supplied arguments.
  return !payload.command.split(/[;\n]/).every(s=>readCommands.has(s.trim()));
}
export function docRepair(operation,payload){return operation==='write_file'&&DOC_PATHS.includes(payload.path);}
export function singaporeDate(epoch=Date.now()){
  return new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Singapore',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(epoch));
}
export function documentEvidence(payload,result,changedAt){
  if(!DOC_PATHS.includes(payload.path)||result.status!=='succeeded'||result.started_at<changedAt)return null;
  const data=result.data;
  if(!data||data.path!==payload.path||data.truncated||typeof data.sha256!=='string')return null;
  const content=typeof data.content==='string'?data.content:typeof payload.content==='string'?payload.content:null;
  const day=singaporeDate(result.finished_at*1000);
  if(content===null||!content.includes('最后更新：'+day))return null;
  return {index:DOC_PATHS.indexOf(payload.path),hash:data.sha256,content};
}
export function sameOriginApproval(request){
  return request.headers.get('origin')===SITE_ORIGIN&&request.headers.get('sec-fetch-site')==='same-origin';
}
