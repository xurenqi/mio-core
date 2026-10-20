import {decideTemporary} from '../../../lib/approval-server';
import {json} from '../../../lib/mio-server';
export const dynamic='force-dynamic';
export async function POST(request:Request){
  if(Number(request.headers.get('content-length')||0)>8192)return json({error:'body_too_large'},413);
  try{await decideTemporary(request);return new Response(null,{status:303,headers:{Location:'/approvals','Cache-Control':'no-store'}});}
  catch{return json({error:'temporary_authorization_denied',message:'临时授权未更改。请刷新审批页，以所有者身份填写 1–1440 整数分钟并确认范围。'},403);}
}
