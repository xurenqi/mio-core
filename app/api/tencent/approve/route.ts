import {tencentDecide} from '../../../../lib/tencent-server';
import {json} from '../../../../lib/mio-server';
export const dynamic='force-dynamic';
export async function POST(request:Request){try{await tencentDecide(request);return new Response(null,{status:303,headers:{Location:'/tencent','Cache-Control':'no-store'}});}catch{return json({error:'approval_denied'},403);}}
