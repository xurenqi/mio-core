import {headers} from 'next/headers';
import {redirect} from 'next/navigation';
import {requireChatGPTUser} from '../chatgpt-auth';
import {actor} from '../../lib/control-server';
export const dynamic='force-dynamic';
export default async function Workbench(){
  await requireChatGPTUser('/workbench');
  try{await actor(new Request('https://mio-core-control.bushymoose16.chatgpt.site/workbench',{headers:await headers()}));}
  catch{return <main className="p-8">需要控制中心所有者身份。</main>;}
  redirect('https://mio-schematic-guest.xuren-qib.chatgpt.site');
}
