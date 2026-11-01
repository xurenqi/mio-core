import {schematicBroker} from '../../../lib/schematic-server';
import {json} from '../../../lib/mio-server';
export const dynamic='force-dynamic';
export async function POST(request:Request) {
  try {return await schematicBroker().machine(request);}
  catch {return json({error:'schematic_agent_unavailable'},503);}
}
