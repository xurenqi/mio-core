'use strict';
const $=id=>document.getElementById(id),copy=x=>JSON.parse(JSON.stringify(x));
let model,draft,events=[],time=0,end=0,last=null,examples=[],running=false,timer=null,busy=false,zoom=1,mode='visual';
let loading=false,svgMarkup=null,traceMarkup=null,runGeneration=0;
const inputViews=new Map(),relayViews=new Map(),deferred=[];
const session=document.querySelector('meta[name="mio-session"]').content;
function el(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
function button(text,fn){const e=el('button',text);e.type='button';e.onclick=fn;return e;}
function text(node,value){value=String(value);if(node.textContent!==value)node.textContent=value;}
function error(message=''){text($('error'),message);if($('error').hidden!==!message)$('error').hidden=!message;}
function stop(){running=false;runGeneration++;clearTimeout(timer);$('run').textContent='▶ 连续运行';$('run-state').textContent='已暂停';}
function lock(value){
  busy=value;const disabled=loading||!model;
  // Simulation ticks are serialized by busy; they do not restyle the controls.
  for(const id of ['run','step','reset','apply','load','import'])if($(id).disabled!==disabled)$(id).disabled=disabled;
  for(const b of $('inputs').querySelectorAll('button'))if(b.disabled!==disabled)b.disabled=disabled;
  if(!value)queueMicrotask(()=>{if(!busy)deferred.shift()?.();});
}
function pauseAndRun(action){stop();if(busy)deferred.push(action);else action();}
async function request(nextModel,nextEvents,nextTime){
  if(window.mioEngine)return window.mioEngine.simulate({model:nextModel,events:nextEvents,time_us:nextTime});
  const response=await fetch('/api/simulate',{method:'POST',headers:{'Content-Type':'application/json','X-Mio-Session':session},body:JSON.stringify({model:nextModel,events:nextEvents,time_us:nextTime})});
  const data=await response.json();if(!response.ok)throw Error(data.error||'仿真请求失败');return data;
}
function show(data){
  last=data;text($('clock'),(time/1000).toFixed(3));$('time').max=end;$('time').value=time;text($('time-label'),(time/1000).toFixed(1)+' ms');
  // SVG is generated solely by the validated Python renderer, which XML-escapes labels.
  if(svgMarkup!==data.svg){$('canvas').innerHTML=data.svg;svgMarkup=data.svg;$('canvas').querySelector('svg').style.width=(100*zoom)+'%';}
  const svg=$('canvas').querySelector('svg');
  for(const c of svg.querySelectorAll('[data-contact]'))c.classList.toggle('closed',!!data.snapshot.contacts[c.dataset.contact]);
  for(const c of svg.querySelectorAll('[data-coil]'))c.classList.toggle('energized',!!data.snapshot.relays[c.dataset.coil]?.coil);
  for(const [id,view]of inputViews)if(!(id in data.snapshot.inputs)){view.button.remove();inputViews.delete(id);}
  for(const [id,pressed]of Object.entries(data.snapshot.inputs)){
    if(!inputViews.has(id)){const b=button('',()=>input(id)),label=el('span');b.className='inputbutton';b.append(el('b',id),label);$('inputs').append(b);inputViews.set(id,{button:b,label});}
    const view=inputViews.get(id);view.button.classList.toggle('pressed',pressed);if(view.button.getAttribute('aria-pressed')!==String(pressed))view.button.setAttribute('aria-pressed',pressed);text(view.label,pressed?'已按下 · 点击松开':'已松开 · 点击按下');
  }
  for(const [id,view]of relayViews)if(!(id in data.snapshot.relays)){view.row.remove();relayViews.delete(id);}
  for(const [id,r]of Object.entries(data.snapshot.relays)){
    if(!relayViews.has(id)){
      const row=el('div',undefined,'relay'),lamps=el('span'),states=[];row.append(el('b',id));
      for(let i=0;i<2;i++){const item=el('span'),lamp=el('i',undefined,'lamp'),label=el('span');item.append(lamp,label);lamps.append(item);states.push({lamp,label});}
      row.append(lamps);$('relays').append(row);relayViews.set(id,{row,states});
    }
    const view=relayViews.get(id);for(const [i,on,label,cls]of [[0,r.coil,r.coil?'得电':'失电','on'],[1,r.pulled,r.pulled?'吸合':'释放','pulled']]){view.states[i].lamp.classList.toggle(cls,on);text(view.states[i].label,label);}
  }
  text($('pending'),`待处理事件 ${data.snapshot.pending_events} · 输入 ${events.length}/500`);
  const traceKey=JSON.stringify(data.trace);
  if(traceMarkup!==traceKey){traceMarkup=traceKey;$('trace').replaceChildren();for(const t of data.trace.slice(-150).reverse()){
    const tr=el('tr');for(const value of [(t.time_us/1000).toFixed(3),({input:'按钮',coil_voltage:'线圈',armature_state:'衔铁',contact_state:'继电器状态',contact_transition:'触点'})[t.event]||t.event,t.device,t.to?'ON / 通':'OFF / 断'])tr.append(el('td',value));$('trace').append(tr);
  }}$('empty').hidden=!!data.trace.length;text($('diagnostics'),data.diagnostics.length?'诊断：'+JSON.stringify(data.diagnostics):'无互锁诊断。日志表显示最近 150 项，导出保留完整记录。');
}
async function advance(target,nextEvents=events){
  if(busy)return false;lock(true);error();try{
    const data=await request(model,nextEvents.filter(e=>e.time_us<=target),target);events=copy(nextEvents);time=target;end=Math.max(end,time);show(data);return true;
  }catch(e){deferred.length=0;stop();error('未应用：'+e.message);return false;}finally{lock(false);}
}
async function input(id,pressed){
  if(busy){deferred.push(()=>input(id,pressed));return;}if(pressed===undefined)pressed=!last.snapshot.inputs[id];const target=Math.min(time+1,60000000);
  // Editing history explicitly forks it: future inputs after the scrub position are discarded.
  const next=events.filter(e=>e.time_us<=time);next.push({time_us:target,device:id,pressed});
  if(await advance(target,next)){end=target;$('time').max=end;}
}
async function tick(generation=runGeneration){
  if(!running||generation!==runGeneration)return;if(busy){timer=setTimeout(()=>tick(generation),100);return;}const target=Math.min(time+Math.round(100000*Number($('rate').value)),60000000);
  const ok=await advance(target);if(generation!==runGeneration)return;if(!ok||target===60000000){stop();return;}if(running)timer=setTimeout(()=>tick(generation),100);
}
async function loadModel(value){
  stop();if(busy){deferred.push(()=>loadModel(value));return;}loading=true;lock(true);error();try{const data=await request(value,[],0);model=copy(value);draft=copy(value);events=[];time=end=0;show(data);renderEditor();$('model').value=JSON.stringify(draft,null,2);}catch(e){error('工程未载入：'+e.message);}finally{loading=false;lock(false);}
}
function select(options,value,change){const s=el('select');for(const [id,label]of options){const o=el('option',label);o.value=id;s.append(o);}s.value=value;s.onchange=()=>change(s.value);return s;}
function renderEditor(){
  const host=$('builder');host.replaceChildren();
  if(draft.common_input){const note=el('p','此工程包含公共输入接线约束。自由改线前可转换为独立逻辑工程；转换后不再验证原物理接线投影。','hint');host.append(note,button('转换为独立逻辑工程',()=>{delete draft.common_input;delete draft.schema;renderEditor();}));}
  const contacts=draft.contacts.map(c=>[c.id,`${c.device} · ${c.mode==='NO'?'常开':'常闭'} · ${c.id}`]);
  const relays=draft.devices.filter(d=>d.kind==='relay').map(d=>[d.id,d.id]);
  function expression(expr,update,depth=0){
    const row=el('div',undefined,'rung');
    if(expr.contact){row.append(el('span','触点 '),select(contacts,expr.contact,v=>{expr.contact=v;}),button('串联扩展',()=>{update({series:[copy(expr),{contact:contacts[0]?.[0]}]});renderEditor();}),button('并联扩展',()=>{update({parallel:[copy(expr),{contact:contacts[0]?.[0]}]});renderEditor();}));}
    else{const kind=expr.series?'series':'parallel';row.append(el('b',kind==='series'?'全部成立 / 串联':'任一成立 / 并联'));
      expr[kind].forEach((child,i)=>{const wrap=el('div');wrap.append(expression(child,v=>expr[kind][i]=v,depth+1));if(expr[kind].length>1)wrap.append(button('删除此条件',()=>{expr[kind].splice(i,1);renderEditor();}));row.append(wrap);});
      row.append(button('＋ 触点',()=>{expr[kind].push({contact:contacts[0]?.[0]});renderEditor();}));}
    return row;
  }
  for(const [i,r]of draft.rungs.entries()){
    const card=el('details',undefined,'rung'),head=el('div',undefined,'runghead');card.open=draft.rungs.length===1;card.append(el('summary',`NETWORK ${String(i+1).padStart(3,'0')} · ${r.coil}`));head.append(el('b','输出线圈'),select(relays,r.coil,v=>{r.coil=v;}));card.append(head,expression(r.logic,v=>r.logic=v));host.append(card);
  }
  const timing=el('div',undefined,'rung');timing.append(el('b','继电器延迟（毫秒）'));
  for(const d of draft.devices.filter(d=>d.kind==='relay')){const row=el('div',undefined,'branch');row.append(el('span',d.id));for(const key of ['operate','release']){
    const label=el('label',key==='operate'?' 吸合 ':' 释放 '),field=el('input');field.type='number';field.min='0.001';field.step='0.001';field.style.width='80px';field.value=(d[key+'_us']??(d[key+'_ms']??(key==='operate'?15:10))*1000)/1000;
    field.onchange=()=>{d[key+'_us']=Math.round(Number(field.value)*1000);delete d[key+'_ms'];};label.append(field);row.append(label);
  }timing.append(row);}host.append(timing);
}
function addDevice(kind){
  if(mode==='json'){error('请先切换到可视化编辑，再新增设备。');return;}
  const prefix=kind==='button'?'SB':'KA';let i=1;while(draft.devices.some(d=>d.id===prefix+i))i++;const id=prefix+i;
  draft.devices.push({id,kind,...(kind==='relay'?{operate_ms:10,release_ms:8}:{})});
  for(const m of ['NO','NC'])draft.contacts.push({id:id+'_'+m,device:id,mode:m});
  if(kind==='relay')draft.rungs.push({coil:id,logic:{contact:draft.contacts[0].id}});renderEditor();
}
function download(name,body,type){const url=URL.createObjectURL(new Blob([body],{type})),a=el('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);}
$('run').onclick=()=>{if(running)stop();else{running=true;$('run').textContent='Ⅱ 暂停';$('run-state').textContent='运行中';tick();}};
$('step').onclick=()=>pauseAndRun(()=>advance(Math.min(time+10000,60000000)));$('reset').onclick=()=>loadModel(model);
$('time').onchange=()=>{const target=Number($('time').value);pauseAndRun(()=>advance(target));};
$('load').onclick=()=>loadModel(examples.find(e=>e.id===$('example').value).model);
$('apply').onclick=()=>{try{loadModel(mode==='json'?JSON.parse($('model').value):draft);}catch(e){error('JSON 格式错误：'+e.message);}};
$('visual-tab').onclick=()=>{if(mode==='json'){try{draft=JSON.parse($('model').value);renderEditor();}catch(e){error('无法切换，请先修正 JSON：'+e.message);return;}}mode='visual';$('visual').hidden=false;$('json-panel').hidden=true;$('visual-tab').setAttribute('aria-pressed','true');$('json-tab').setAttribute('aria-pressed','false');};
$('json-tab').onclick=()=>{if(mode!=='json')$('model').value=JSON.stringify(draft,null,2);mode='json';$('visual').hidden=true;$('json-panel').hidden=false;$('visual-tab').setAttribute('aria-pressed','false');$('json-tab').setAttribute('aria-pressed','true');};
$('add-button').onclick=()=>addDevice('button');$('add-relay').onclick=()=>addDevice('relay');
$('add-rung').onclick=()=>{error('每个继电器恰好对应一条线路。点击“＋ 继电器”可创建新输出线路。');};
for(const id of ['export','export-json'])$(id).onclick=()=>{try{const value=mode==='json'?JSON.parse($('model').value):draft;download('mio-project.json',JSON.stringify(value,null,2),'application/json');}catch(e){error(e.message);}};
$('svg').onclick=()=>{if(!last)return;const svg=$('canvas').querySelector('svg').cloneNode(true);svg.removeAttribute('style');svg.insertAdjacentHTML('afterbegin','<style>.closed .wire{stroke:#20a166;stroke-width:3}.energized>path.wire{stroke:#d8892e;stroke-width:3}</style>');download('mio-schematic.svg',new XMLSerializer().serializeToString(svg),'image/svg+xml');};
$('report').onclick=()=>{if(last)download('mio-simulation.json',JSON.stringify({model,events,time_us:time,snapshot:last.snapshot,trace:last.trace,diagnostics:last.diagnostics},null,2),'application/json');};
function setZoom(value){zoom=Math.max(.4,Math.min(3,value));$('zoom-label').textContent=Math.round(zoom*100)+'%';const svg=$('canvas').querySelector('svg');if(svg)svg.style.width=(zoom*100)+'%';}
$('zoom-in').onclick=()=>setZoom(zoom+.2);$('zoom-out').onclick=()=>setZoom(zoom-.2);
$('import').onclick=()=>$('file').click();$('file').onchange=async()=>{const f=$('file').files[0];if(!f)return;if(f.size>131072){error('文件最大 128 KiB');return;}try{await loadModel(JSON.parse(await f.text()));}catch(e){error('导入失败：'+e.message);}$('file').value='';};
window.addEventListener('pagehide',stop);
(async()=>{try{lock(true);error('首次打开正在载入浏览器仿真内核，请稍候…');await window.mioEngine.ready;error();lock(false);const r=await fetch('./examples.json');if(!r.ok)throw Error('无法读取示例');examples=await r.json();for(const e of examples){const o=el('option',e.name);o.value=e.id;$('example').append(o);}await loadModel(examples[0].model);}catch(e){error(e.message);}})();
