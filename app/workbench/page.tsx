import {headers} from 'next/headers';
import {requireChatGPTUser} from '../chatgpt-auth';
import {actor} from '../../lib/control-server';
export const dynamic='force-dynamic';
export default async function Workbench(){
  await requireChatGPTUser('/workbench');
  try{await actor(new Request('https://mio-core-control.bushymoose16.chatgpt.site/workbench',{headers:await headers()}));}
  catch{return <main className="p-8">需要控制中心所有者身份。</main>;}
  return <main style={{height:'100dvh',display:'flex',flexDirection:'column'}}>
    <nav style={{padding:'8px 16px',fontSize:12,background:'#fff',borderBottom:'1px solid #dce2db'}}><a href="/">← 控制中心</a><span style={{marginLeft:16,color:'#66786b'}}>电路工坊 · 在当前设备仿真，关闭页面即停止 · 工程请主动导出保存</span></nav>
    <iframe title="电路工坊可视化仿真" src="/schematic/index.html" style={{border:0,width:'100%',flex:1,minHeight:0}} sandbox="allow-scripts allow-same-origin allow-downloads allow-top-navigation-by-user-activation"/>
  </main>;
}
