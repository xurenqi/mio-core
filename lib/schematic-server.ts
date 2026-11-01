import {env} from 'cloudflare:workers';
import {actor} from './control-server';
import {createBroker, schemaInfo} from './schematic-broker.mjs';

export function schematicBroker() {
  return createBroker({db:env.DB, secret:env.MIO_SCHEMATIC_AGENT_SECRET});
}
export async function schematicTool(request:Request,name:string,args:any) {
  const owner=await actor(request);
  if(name==='schematic_schema') {
    if(!args||Array.isArray(args)||Object.keys(args).length)throw Error('schema accepts no arguments');
    return schemaInfo();
  }
  if(name==='schematic_submit')return schematicBroker().submit(owner,args);
  if(name==='schematic_result') {
    if(!args||Object.keys(args).length!==1||typeof args.request_id!=='string')throw Error('request_id required');
    return schematicBroker().result(owner,args.request_id);
  }
  throw Error('unknown schematic tool');
}
