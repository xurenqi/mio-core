import {tencentMachine} from '../../../../lib/tencent-server';
export const dynamic='force-dynamic';
export async function POST(request:Request){return tencentMachine(request);}
