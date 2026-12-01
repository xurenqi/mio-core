import { L1_MAX_LENGTH } from './cognition-admin';
import { escapeHtml as esc } from './yuexi-workbench-style';
import { workbenchData } from './yuexi-workbench-data';

const root = '/yuexi/memory';
const layers = [['L0','核心规则'],['L1','身份设定'],['L2','长期认知'],['L3.1','近期对话'],
  ['L3.2','短期记忆'],['L3.3','自留留言'],['L4','完整档案']] as const;
const field = (name:string,value:unknown) => `<input type="hidden" name="${name}" value="${esc(value)}">`;
const documentName = /^auto-[a-f0-9]{32}\.md$/;
const revision = /^(?:[a-f0-9]{64}|missing)$/;
const version = /^[a-f0-9]{32}$/;
const text = (value:unknown) => `<pre>${esc(value)}</pre>`;
const list = (value:unknown): any[] => Array.isArray(value) ? value : [];
export const memoryURL = (layer = '', params: Record<string,string> = {}) => {
  const query = new URLSearchParams({view:'memory', ...params});
  if (layer) query.set('layer',layer);
  return root + '?' + query.toString();
};
const link = (layer:string,label:string,params:Record<string,string>={}) =>
  `<a class="link" href="${esc(memoryURL(layer,params))}">${label}</a>`;
const error = (result:any) => result?.state === 'authorization_required'
  ? '<p><a href="/yuexi">请先完成月汐独立授权</a></p>'
  : '<p>暂时无法读取，请稍后刷新。</p>';
const timestamp = (seconds: unknown) => typeof seconds === 'number' && Number.isFinite(seconds)
  ? new Date(seconds*1000).toLocaleString('zh-CN',{timeZone:'UTC',hour12:false})+' UTC' : '时间未记录';

function editForm(layer:string, action:string, rev:string, controls:string, extra='', label='保存') {
  return `<form method="post" action="${root}" class="editor">${field('layer',layer)}${field('action',action)}
${field('expected_revision',rev)}${extra}${controls}<button>${label}</button></form>`;
}

function versionItems(result:any): string[] {
  if (!result || typeof result !== 'object') return [];
  if (Array.isArray(result)) return result.flatMap(versionItems);
  if (typeof result.text === 'string') {
    try { return versionItems(JSON.parse(result.text)); } catch { return []; }
  }
  const id = result.version ?? result.id ?? result.version_id;
  return typeof id === 'string' && version.test(id) ? [id] :
    ['versions','history','content','answer','structuredContent'].flatMap(key => {
      const value = result[key];
      if (typeof value === 'string') {
        try { return versionItems(JSON.parse(value)); } catch { return []; }
      }
      return versionItems(value);
    });
}

async function browse(owner:string,layer:string,query:URLSearchParams) {
  const conversation = query.get('conversation')?.slice(0,80) || null;
  const search = query.get('q')?.slice(0,120) || '';
  const start = query.get('start') || null;
  const end = query.get('end') || null;
  const before = Number(query.get('before')) || null;
  const response = await workbenchData(owner,{layer,action:'browse',conversation,query:search,start,end,before});
  if (response.state !== 'done') return error(response);
  const sessions = list(response.sessions).map(row => row.conversation);
  if (conversation && !sessions.includes(conversation)) sessions.unshift(conversation);
  const options = sessions.map((id,i) =>
    `<option value="${esc(id)}"${id===conversation?' selected':''}>${id==='L3.3'?'L3.3 历史留言':esc('会话 '+(i+1)+' · '+id)}</option>`).join('');
  const form=`<form method="get" action="${root}">${field('view','memory')}${field('layer',layer)}
<label>搜索<input name="q" value="${esc(search)}" maxlength="120"></label>
<label>会话<select name="conversation"><option value="">全部会话</option>${options}</select></label>
<label>起始日期（UTC）<input type="date" name="start" value="${esc(start)}"></label>
<label>结束日期（UTC）<input type="date" name="end" value="${esc(end)}"></label><button>筛选</button></form>`;
  const rows=list(response.items).map(item=>`<details class="record"><summary>#${esc(item.id)} · ${esc(timestamp(item.created))}
${item.source_kind==='l33_note'?' · 历史留言':''}</summary>
${item.omitted?'<p>原文超出单条展示上限。</p>':text([item.user,item.assistant].filter(Boolean).join('\n\n'))}</details>`).join('');
  const next=response.next_before;
  return form+(rows||'<p>没有符合条件的记录。</p>')+(next ? link(layer,'较早记录',{
    before:String(next),q:search,start:start??'',end:end??'',conversation:conversation??'',
  }) : '');
}

async function shortMemory(owner:string,query:URLSearchParams) {
  const requested=query.get('name')||'';
  const name=documentName.test(requested)?requested:'';
  const after=query.get('after');
  const files=await workbenchData(owner,{layer:'L3.2',action:'list',after:after&&documentName.test(after)?after:null});
  if (files.state !== 'done') return error(files);
  const docList=list(files.documents).map((doc,i) =>
    `<li>${link('L3.2',esc('文档 '+(i+1)+' · '+doc.characters+' 字'),{name:doc.name})}</li>`).join('');
  let result=`<ul class="documents">${docList}</ul>${files.next_after?link('L3.2','更多文档',{after:files.next_after}):''}`;
  if (!name && query.get('mode')==='new') {
    const draft='auto-'+crypto.randomUUID().replaceAll('-','')+'.md';
    return result+editForm('L3.2','create','missing','<label>新记忆<textarea name="content" required></textarea></label>',field('name',draft))+link('L3.2','取消');
  }
  if (!name) return result+link('L3.2','新增文档',{mode:'new'});
  const mode=query.get('mode');
  const first=await workbenchData(owner,{layer:'L3.2',action:'read',name,offset:0});
  if (first.state!=='done' && first.state!=='missing') return error(first);
  if (first.state==='missing' && mode!=='history') return result+link('L3.2','历史版本',{name,mode:'history'});
  let value=first.content??'';
  let offset=first.next_offset;
  if (mode==='history') {
    const response=await workbenchData(owner,{layer:'L3.2',action:'history',name});
    const versions=[...new Set(versionItems(response.history))];
    return result+`<h3>历史版本</h3>${versions.map(id=>editForm('L3.2','restore',first.revision,
      `<span>${esc(id)}</span>`,field('name',name)+field('version',id),'恢复')).join('')||'<p>暂无可恢复版本。</p>'}`;
  }
  while (Number.isInteger(offset) && offset>0 && offset<65536) {
    const part=await workbenchData(owner,{layer:'L3.2',action:'read',name,offset});
    if (part.state!=='done'||part.revision!==first.revision) return result+'<p>读取期间版本已变更，请刷新。</p>';
    value+=part.content;
    if (part.next_offset!==null && part.next_offset<=offset) break;
    offset=part.next_offset;
  }
  if (offset!==null) return result+'<p>文档读取未完成，请刷新。</p>';
  if (mode==='edit') {
    const bytes=new TextEncoder().encode(JSON.stringify(value)).length;
    if(bytes>5400) {
      const rows=value.split('\n').filter((line:string)=>/^- \[(unknown|\d{4}-)/.test(line));
      result+=rows.length ? rows.map((line:string,i:number)=>editForm('L3.2','edit_entry',first.revision,
        `<label>第 ${i+1} 条<input name="content" value="${esc(line.slice(line.indexOf('] ')+2))}" required></label>`,
        field('name',name)+field('index',i))).join('') : '<p>旧格式文档超过单次保存上限。可查看历史版本。</p>';
    } else {
      result+=editForm('L3.2','replace',first.revision,`<label>记忆正文<textarea name="content" required>${esc(value)}</textarea></label>`,field('name',name));
    }
    return result+link('L3.2','取消',{name});
  }
  return result+text(value)+`<div class="actions">${link('L3.2','编辑',{name,mode:'edit'})}
${link('L3.2','历史版本',{name,mode:'history'})}${link('L3.2','刷新',{name})}</div>`;
}

async function coreMemory(owner:string,layer:string,query:URLSearchParams) {
  const current=await workbenchData(owner,{layer,action:'read'});
  if(current.state!=='done') return error(current);
  const mode=query.get('mode');
  const reason='<label>修改原因<input name="reason" maxlength="200" required></label>';
  if(mode==='edit' && layer==='L3.3') return editForm(layer,'replace',current.revision,
    `<label>留言正文<textarea name="content" required>${esc(current.content)}</textarea></label>${reason}`)+link(layer,'取消');
  if(mode==='edit') return editForm(layer,'replace',current.revision,
    `<label>正文${layer==='L1'?'（最多 '+L1_MAX_LENGTH+' 字符）':''}<textarea name="content" required ${layer==='L1'?'':'maxlength="2300"'}>${esc(current.content)}</textarea></label>${reason}`)+link(layer,'取消');
  if(mode==='history') {
    const history=await workbenchData(owner,{layer,action:'history'});
    if(history.state!=='done') return error(history);
    return list(history.entries).map(entry=>`<article class="record"><p>${esc(timestamp(entry.created))} · ${esc(entry.reason??'')}</p>
${(layer==='L3.3'||entry.outcome==='done')?editForm(layer,'rollback',current.revision,reason,field('entry_id',entry.id),'恢复修改前版本'):''}</article>`
    ).join('')||'<p>暂无历史版本。</p>';
  }
  if(mode==='delete' && layer==='L3.3' && current.content) return editForm(layer,'discard',current.revision,reason,'','删除留言')+link(layer,'取消');
  return text(current.content??'暂无内容')+
    `<div class="actions">${link(layer,current.content?'编辑':'新增',{mode:'edit'})}${layer==='L3.3'&&current.content?link(layer,'删除',{mode:'delete'}):''}${link(layer,'历史版本',{mode:'history'})}${link(layer,'刷新')}</div>`;
}

export async function renderMemory(owner:string,query:URLSearchParams) {
  const selected=query.get('layer');
  const body=await (async()=>{
    if (!layers.some(([id])=>id===selected) || !selected) return '';
    try {
      if(selected==='L3.1'||selected==='L4') return await browse(owner,selected,query);
      if(selected==='L3.2') return await shortMemory(owner,query);
      return await coreMemory(owner,selected,query);
    } catch { return error(null); }
  })();
  const notices:Record<string,string>={saved:'已保存。',conflict:'版本已更新，请刷新后重试。',busy:'月汐正在处理任务，请稍后再试。',
    failed:'操作未确认。请刷新核对当前版本后再操作。',invalid:'输入不符合要求，或请求超过签名传输上限。',
    authorization_required:'需要有效的月汐独立授权。'};
  const notice=notices[query.get('result')||''];
  return (notice?`<p role="status" class="note">${notice}</p>`:'')+layers.map(([id,name])=>{
    const open=id===selected;
    return `<section class="panel memory-fold${open?' open':''}"><h2><a aria-expanded="${open}" href="${esc(memoryURL(open?'':id))}">
<span class="layer-id">${id}</span>${name}<span aria-hidden="true">${open?'▾':'▸'}</span></a></h2>${open?`<div class="fold-body">${body}</div>`:''}</section>`;
  }).join('');
}

export async function saveMemory(owner:string,form:URLSearchParams) {
  const layer=form.get('layer')||'';
  const action=form.get('action')||'';
  const expected_revision=form.get('expected_revision')||'';
  const name=form.get('name')||'';
  const target = (result:string) => memoryURL(layer,{result,...(documentName.test(name)?{name}:{})});
  if(new Set(form.keys()).size!==[...form.keys()].length || !revision.test(expected_revision)) return target('invalid');
  let input: Record<string,unknown>={layer,action,expected_revision};
  if (layer==='L3.2' && documentName.test(name)) {
    input.name=name;
    if (['create','replace','edit_entry'].includes(action)) {
      const content=form.get('content')||'';
      if (!content.trim()||new TextEncoder().encode(JSON.stringify(content)).length>6000) return target('invalid');
      input.content=content;
      if(action==='edit_entry') {
        if(!/^\d{1,3}$/.test(form.get('index')||'')) return target('invalid');
        input.index=Number(form.get('index'));
      }
    } else if(action==='restore' && version.test(form.get('version')||'')) input.version=form.get('version');
    else return target('invalid');
  } else if ((['L0','L1','L2'].includes(layer) && ['replace','rollback'].includes(action)) ||
      (layer==='L3.3' && ['replace','rollback','discard'].includes(action))) {
    const reason=form.get('reason')?.trim()||'';
    if (!reason||reason.length>200) return target('invalid');
    input.reason=reason;
    if(action==='replace') input.content=form.get('content');
    else if(action==='rollback') {
      const entry_id=Number(form.get('entry_id'));
      if(!Number.isSafeInteger(entry_id)||entry_id<1) return target('invalid');
      input.entry_id=entry_id;
    }
  } else return target('invalid');
  try {
    const response=await workbenchData(owner,input);
    return target(response.state==='done'?'saved':['busy','conflict','authorization_required'].includes(response.state)?response.state:'failed');
  } catch(e) { return target(e instanceof Error && e.message==='reme_request_size'?'invalid':'failed'); }
}
