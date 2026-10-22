import {downloadArchive} from '../../../../lib/download-server';
export const dynamic='force-dynamic';
export async function GET(request:Request,context:{params:Promise<{id:string}>}){return downloadArchive(request,(await context.params).id);}
