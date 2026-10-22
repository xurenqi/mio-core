import {loadPyodide} from './runtime/pyodide.mjs';
import createPyodideModule from './runtime/engine-factory.js';
let python;
const ready=(async()=>{
  python=await loadPyodide({indexURL:new URL('./runtime/',import.meta.url).href,createPyodideModule});
  const response=await fetch(new URL('./python-sources.json',import.meta.url));
  if(!response.ok)throw Error('仿真源码载入失败');
  const bundle=await response.json();
  for(const [path,content]of Object.entries(bundle.sources)){
    if(!path.startsWith('/mio/')||path.includes('..'))throw Error('无效源码路径');
    python.FS.mkdirTree(path.slice(0,path.lastIndexOf('/')));python.FS.writeFile(path,content);
  }
  python.runPython('import sys,json\nsys.path.insert(0,"/mio/workbench")\nfrom engine import simulate');
  return true;
})();
self.onmessage=async({data})=>{
  try{
    await ready;
    if(data.type==='init'){self.postMessage({id:data.id,result:true});return;}
    if(data.type!=='simulate'||typeof data.json!=='string'||new TextEncoder().encode(data.json).length>131072)throw Error('仿真请求超限');
    python.globals.set('_mio_request',data.json);
    const output=python.runPython('json.dumps(simulate(json.loads(_mio_request)),ensure_ascii=False)');
    python.globals.delete('_mio_request');self.postMessage({id:data.id,result:JSON.parse(output)});
  }catch(e){self.postMessage({id:data.id,error:String(e.message||e).slice(-500)});}
};
