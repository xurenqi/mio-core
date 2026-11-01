import {schematicTool} from '../../../lib/schematic-server';
import {json,readBody} from '../../../lib/mio-server';
import {allowedOrigin} from '../../../lib/mio-core.mjs';
export const dynamic='force-dynamic';
function failure(error:unknown) {
  const message=error instanceof Error?error.message:'Invalid request';
  if(message==='owner_required')return json({error:'owner_required'},403);
  return json({error:message.slice(0,300)},message==='request_not_found'?404:400);
}
export async function GET(request:Request) {
  if(!allowedOrigin(request))return json({error:'Origin denied'},403);
  const id=new URL(request.url).searchParams.get('request_id');
  try {return json(await schematicTool(request,id?'schematic_result':'schematic_schema',id?{request_id:id}:{}));}
  catch(e) {return failure(e);}
}
export async function POST(request:Request) {
  if(!allowedOrigin(request))return json({error:'Origin denied'},403);
  if((request.headers.get('Content-Type')||'').split(';')[0].trim()!=='application/json')return json({error:'Expected application/json'},415);
  try {return json(await schematicTool(request,'schematic_submit',JSON.parse(await readBody(request,131072))),202);}
  catch(e) {return failure(e);}
}
