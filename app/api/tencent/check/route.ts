import {sameOriginApproval} from '../../../../lib/behavior.mjs';
import {tencentTool} from '../../../../lib/tencent-server';
import {json} from '../../../../lib/mio-server';
export const dynamic='force-dynamic';
export async function POST(request:Request){
 if(!sameOriginApproval(request))return json({error:'origin_denied'},403);
 try{await tencentTool(request,'execute_tencent_server_command',{command:'id',request_key:crypto.randomUUID()});return new Response(null,{status:303,headers:{Location:'/tencent','Cache-Control':'no-store'}});}catch{return json({error:'check_unavailable'},503);}
}
