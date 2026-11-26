import {env} from 'cloudflare:workers';
import {freshYuexiDecision} from '../../../../lib/yuexi-dispatch.mjs';
import {readBody} from '../../../../lib/mio-server';
export const dynamic='force-dynamic';
export async function POST(request:Request) {
  try {
    const bindings=env as typeof env & {MIO_YUEXI_SECRET?:string; MIO_YUEXI_MEMORY_PILOT?:string};
    if(bindings.MIO_YUEXI_MEMORY_PILOT!=='synthetic-v1') return new Response(null,{status:403});
    const raw=await readBody(request,1024);
    const result=await freshYuexiDecision({db:env.DB,secret:bindings.MIO_YUEXI_SECRET,
      raw,signature:request.headers.get('x-mio-yuexi-fresh')});
    return new Response(result.body,{headers:{'content-type':'application/json',
      'cache-control':'no-store','x-mio-yuexi-fresh-reply':result.signature}});
  } catch {return new Response(null,{status:403,headers:{'cache-control':'no-store'}});}
}
