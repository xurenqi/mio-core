import {decideApproval} from '../../../lib/approval-server';
import {json} from '../../../lib/mio-server';
export const dynamic='force-dynamic';
export async function POST(request:Request){
  if(Number(request.headers.get('content-length')||0)>8192)return json({error:'body_too_large'},413);
  try{await decideApproval(request);return new Response(null,{status:303,headers:{Location:'/approvals','Cache-Control':'no-store'}});}
  catch(e){const code=e instanceof Error?e.message:'';return json({error:['checks_need_review','rules_acceptance_expired','approval_already_used'].includes(code)?code:'approval_denied',message:'审批未执行。请返回 /approvals 刷新；检查未通过时先补齐文档，或由所有者明确批准本项例外。'},403);}
}
