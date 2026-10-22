// Only fixed simulation calls; user JSON is data, never executable Python.
(()=>{
  const worker=new Worker('./browser-worker.js?loader=2',{type:'module'}),pending=new Map();let sequence=0,failed=false;
  function fail(message){failed=true;worker.terminate();for(const p of pending.values()){clearTimeout(p.timer);p.reject(Error(message));}pending.clear();}
  worker.onerror=()=>fail('浏览器仿真内核启动失败，请刷新重试。');
  worker.onmessage=({data})=>{const p=pending.get(data.id);if(!p)return;pending.delete(data.id);clearTimeout(p.timer);data.error?p.reject(Error(data.error)):p.resolve(data.result);};
  function call(type,value,timeout){return new Promise((resolve,reject)=>{if(failed){reject(Error('内核已停止，请刷新页面重新加载。'));return;}const id=++sequence,timer=setTimeout(()=>fail('仿真内核超时，已停止计算；请刷新重试。'),timeout);pending.set(id,{resolve,reject,timer});worker.postMessage({id,type,json:JSON.stringify(value)});});}
  window.mioEngine={ready:call('init',null,90000),simulate:value=>call('simulate',value,15000)};
  window.addEventListener('pagehide',()=>fail('页面已关闭'));
})();
