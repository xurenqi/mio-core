import {machine} from '../../../../lib/control-server';
export const dynamic='force-dynamic';
export async function POST(request:Request){return machine(request,'poll');}
