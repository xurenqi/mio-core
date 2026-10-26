import {tencentDecideTemporary} from '../../../../lib/tencent-server';
import {json} from '../../../../lib/mio-server';
export const dynamic='force-dynamic';
export async function POST(request:Request){
 try{await tencentDecideTemporary(request);return new Response(null,{status:303,headers:{Location:'/tencent','Cache-Control':'no-store'}});}
 catch{return json({error:'temporary_authorization_denied',message:'临时授权未更改。请返回腾讯云页面刷新后，由本人填写授权时长并确认范围。'},403);}
}
