import { workbenchData } from '../../../lib/yuexi-workbench-data';
import { renderMemory, saveMemory } from '../../../lib/yuexi-workbench-memory';
import { env } from 'cloudflare:workers';
import { actor } from '../../../lib/control-server';
import { idleCognitionSettings } from '../../../lib/idle-cognition-settings';
import { readMemoryLayer } from '../../../lib/memory-layer-server';
import { remeTaskTool } from '../../../lib/reme-task-server';
import { scheduleEvents } from '../../../lib/yuexi-schedule.mjs';
import { escapeHtml as esc, navigation, workbenchPage, type WorkbenchTab } from '../../../lib/yuexi-workbench-style';

export const dynamic = 'force-dynamic';

const number = (value: unknown) => typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
const count = (value: unknown) => number(value) ? Number(value).toLocaleString('zh-CN') : '未报告';
function panel(title: string, body: string, href?: string, label = '查看') {
  return `<article class="panel"><div class="panel-head"><h2>${title}</h2>${href ? `<a class="link" href="${href}">${label}</a>` : ''}</div>${body}</article>`;
}

function stateMessage(result: { state?: string } | null) {
  if (result?.state === 'authorization_required') return '<p><a href="/yuexi">请先完成月汐独立授权</a></p>';
  if (result?.state === 'too_large') return '<p>当前回复超出读取上限。</p>';
  return '<p>暂时无法读取，请稍后刷新。</p>';
}

function responseStatus(...results: ({ state?: string } | null)[]) {
  return results.some(result => result?.state === 'authorization_required') ? 403 : 200;
}

async function observe<T>(value: Promise<T>): Promise<T | null> {
  try { return await value; } catch { return null; }
}

function maintenance(result: Awaited<ReturnType<typeof readMemoryLayer>> | null) {
  const memory = result?.state === 'done' ? result.data : null;
  if (!memory) return stateMessage(result);
  const max = number(memory.hard_limit) && memory.hard_limit > 0 ? memory.hard_limit : null;
  return `<div class="big">${count(memory.tokens)} <span>tokens</span></div>
<p class="metric-label">当前整理计量</p>
${max && number(memory.tokens) ? `<meter min="0" max="${max}" value="${Math.min(max, memory.tokens)}" aria-label="当前整理计量"></meter>
<p class="metric-label">强制整理阈值 ${count(max)} tokens</p>` : ''}
<div class="thresholds"><div class="threshold"><strong>2,000</strong><small>每 10 个成功轮次</small></div>
<div class="threshold"><strong>3,000</strong><small>独立 5 个成功轮次</small></div>
<div class="threshold"><strong>4,000</strong><small>每轮检查</small></div>
${max ? `<div class="threshold"><strong>${count(max)}</strong><small>强制整理</small></div>` : ''}</div>
<div class="note">待维护 ${count(memory.maintenance?.pending ?? 0)} · 部分完成 ${count(memory.maintenance?.partial ?? 0)} · 等待模型 ${count(memory.maintenance?.waiting_glm ?? 0)}</div>`;
}

function handoff(result: Awaited<ReturnType<typeof readMemoryLayer>> | null) {
  const note = result?.state === 'done' ? result.data : null;
  if (!note) return stateMessage(result);
  return `${note.content ? `<pre>${esc(note.content)}</pre>` : '<div class="empty-note">暂无留言</div>'}
<div class="meta"><span>修订 <strong>${count(note.revision)}</strong></span><span>创建 <strong>${esc(note.created_utc || '—')}</strong></span><span>更新 <strong>${esc(note.updated_utc || '—')}</strong></span><span>只读</span></div>`;
}

const usageTime=(seconds:unknown)=>typeof seconds==='number'&&Number.isFinite(seconds)
  ? esc(new Date(seconds*1000).toLocaleString('zh-CN',{timeZone:'Asia/Singapore',hour12:false}))+' GMT+8' : '时间未记录';

function usageTable(samples: unknown) {
  if (!Array.isArray(samples) || !samples.length) return '<p>该任务没有可显示的模型用量回执。</p>';
  const rows = samples.filter(item => item && typeof item === 'object').map(item => {
    const rate = typeof item.cache_hit_rate === 'number' && item.cache_hit_rate >= 0 && item.cache_hit_rate <= 1
      ? `${(item.cache_hit_rate * 100).toFixed(1)}%` : '未报告';
    const cost = typeof item.reported_cost === 'number' && Number.isFinite(item.reported_cost) &&
      item.reported_cost >= 0 && ['CNY', 'USD'].includes(item.cost_currency)
      ? `${item.reported_cost} ${item.cost_currency}` : '未报告';
    return `<tr><td>${usageTime(item.stage_started_at)}</td><td>${esc(item.model || item.provider || '未知')}</td><td>${count(item.input)}</td><td>${count(item.output)}</td><td>${count(item.cache_hit)}</td><td>${count(item.cache_miss)}</td><td>${rate}</td><td>${cost}</td></tr>`;
  }).join('');
  return `<div class="tablewrap" tabindex="0" aria-label="模型用量表"><table><thead><tr>
<th>调用时间</th><th>模型</th><th>输入</th><th>输出</th><th>命中</th><th>未命中</th><th>命中率</th><th>费用</th>
</tr></thead><tbody>${rows}</tbody></table></div>`;
}

function usageSummary(result:any) {
  if (result?.state!=='done') return stateMessage(result);
  const t=result.totals;
  if (!t) return '<p><a href="?view=usage">返回最新记录查看统计</a></p>';
  const all=t.hit+t.miss;
  return `<div class="big">${count(t.calls)} <span>次调用</span></div><div class="stats">
<div><strong>${count(t.input)}</strong><small>已记录输入</small></div>
<div><strong>${count(t.output)}</strong><small>已记录输出</small></div>
<div><strong>${all>0?(100*t.hit/all).toFixed(1)+'%':'未报告'}</strong><small>缓存命中</small></div></div>`;
}

function settings() {
  const row = (href: string, title: string, subtitle: string) =>
    `<div class="line-row"><div><a href="${href}"><strong>${title}</strong></a><small>${subtitle}</small></div></div>`;
  return `<div class="sections">${panel('授权与安全', row('/yuexi', '独立授权', '授权期限、偏好与撤销'))}
${panel('模型与维护', row('/yuexi/models', '模型角色', '推理、审核及压缩模型') +
  row('/yuexi/context', '上下文与摘要', '摘要预算与模型') +
  row('/yuexi/auto-memory', '自动日常记忆', '整理开关与设置'))}</div>`;
}

export async function GET(request: Request) {
  const query = new URL(request.url).searchParams;
  const task = query.get('task') ?? '';
  const view = query.get('view');
  const tab: WorkbenchTab = view === 'memory' || view === 'usage' || view === 'activity' || view === 'settings' ? view :
    task ? 'usage' : 'overview';
  let owner: string;
  try { owner = await actor(request); }
  catch { return workbenchPage(tab, panel('登录', '<p>请先通过控制中心登录。</p>'), 403); }

  if (tab === 'settings') return workbenchPage(tab, settings());
  if (tab === 'usage') {
    const before=Number(query.get('before'))||null;
    const archive=await observe(workbenchData(owner,{layer:'usage',action:'browse',before}));
    const old=/^[a-f0-9]{32}$/.test(task)?await observe(remeTaskTool(request,'yuexi_task_status',{task_id:task})):null;
    const rows=archive?.state==='done'&&Array.isArray(archive.items)?archive.items.map((row:any)=>
      `<details class="record"><summary>${esc(row.samples?.at(-1)?.model||row.samples?.at(-1)?.provider||'模型')} ·
${usageTime(row.samples?.at(-1)?.stage_started_at)} · ${count(row.total_samples)} 次 · ${esc(row.state)}</summary>
${usageTable(row.samples)}</details>`).join(''):'';
    const next=archive?.next_before;
    const history=archive?.state==='done'?(rows||'<p>暂无调用回执。</p>')+
      (next?`<p><a class="link" href="?view=usage&amp;before=${next}">较早记录</a></p>`:''):stateMessage(archive);
    return workbenchPage(tab,panel('累计用量',usageSummary(archive))+
      `<div class="wide">${panel('调用历史',history)}</div>${task?panel('指定任务回执',old?.task_id?usageTable(old.model_usage):stateMessage(old)):''}`,
      responseStatus(archive));
  }

  if (tab === 'activity') {
    const bindings = env as typeof env & { MIO_YUEXI_SECRET?: string };
    const [idle, reminders, memory] = await Promise.all([
      observe(idleCognitionSettings(owner)),
      bindings.MIO_YUEXI_SECRET ? observe(scheduleEvents({db: bindings.DB, owner, secret: bindings.MIO_YUEXI_SECRET})) : null,
      observe(readMemoryLayer(owner, { layer: 'L3.2' })),
    ]);
    const idleBody = idle?.state === 'done'
      ? `<p>${idle.settings.enabled ? '已开启' : '已关闭'} · 唤醒间隔 ${count(idle.settings.interval_seconds)} 秒</p>`
      : stateMessage(idle);
    const reminderBody = reminders?.state === 'done' && Array.isArray(reminders.items)
      ? reminders.items.slice(0, 5).map(entry =>
        `<div class="line-row"><div><strong>${esc(entry.subject)}</strong><small>${esc(entry.fired_at)}</small></div><span>${entry.acknowledged_at ? '已确认' : '已执行'}</span></div>`
      ).join('') || '<p>暂无提醒回执。</p>' : stateMessage(reminders);
    return workbenchPage(tab, `<div class="sections">${panel('空闲自主思考', idleBody, '/yuexi/idle', '查看设置')}
${panel('提醒回执', reminderBody, '/yuexi/reminders', '全部回执')}</div>
<div class="wide">${panel('记忆整理', maintenance(memory), '/yuexi/auto-memory', '查看设置')}</div>`, responseStatus(idle, reminders, memory));
  }

  if (tab === 'memory') {
    return workbenchPage(tab,await renderMemory(owner,query,async()=>handoff(
      await observe(readMemoryLayer(owner,{layer:'L3.3'})))));
  }

  const bindings=env as typeof env & {MIO_YUEXI_SECRET?:string};
  const [memory,note,usage,idle,reminders]=await Promise.all([
    observe(readMemoryLayer(owner,{layer:'L3.2'})),observe(readMemoryLayer(owner,{layer:'L3.3'})),
    observe(workbenchData(owner,{layer:'usage',action:'browse',before:null})),
    observe(idleCognitionSettings(owner)),
    bindings.MIO_YUEXI_SECRET?observe(scheduleEvents({db:bindings.DB,owner,secret:bindings.MIO_YUEXI_SECRET})):null,
  ]);
  const latest=reminders?.state==='done'&&Array.isArray(reminders.items)?reminders.items[0]:null;
  const activity=`<div class="line-row"><a href="/yuexi/idle">空闲自主思考</a><span>${idle?.state==='done'?(idle.settings.enabled?'已开启':'已关闭'):'暂不可读'}</span></div>
<div class="line-row"><a href="/yuexi/reminders">提醒回执</a><span>${latest?esc(latest.subject):reminders?.state==='done'?'暂无':'暂不可读'}</span></div>`;
  return workbenchPage(tab,`<div class="grid">${panel('记忆整理',maintenance(memory),navigation('memory'),'查看分层')}
${panel('缓存与用量',usageSummary(usage),navigation('usage'),'调用历史')}</div>
<div class="sections">${panel('留给下一次的自己',handoff(note),navigation('memory')+'&amp;layer=L3.3','L3.3')}
${panel('自主活动',activity,navigation('activity'),'查看活动')}</div>`,responseStatus(memory,note,usage));
}

export async function POST(request:Request) {
  if (request.headers.get('origin')!=='https://mio-core-control.xuren-qib.chatgpt.site') return new Response(null,{status:403});
  if (request.headers.get('content-type')?.split(';')[0]!=='application/x-www-form-urlencoded') return new Response(null,{status:415});
  let owner:string;
  try { owner=await actor(request); } catch { return new Response(null,{status:403}); }
  const reader=request.body?.getReader();
  if(!reader) return new Response(null,{status:400});
  let bytes=0, body='';
  const decoder=new TextDecoder();
  for(;;) {
    const part=await reader.read();
    if(part.done) break;
    bytes+=part.value.length;
    if(bytes>28000) { await reader.cancel(); return new Response(null,{status:413}); }
    body+=decoder.decode(part.value,{stream:true});
  }
  body+=decoder.decode();
  const location=await saveMemory(owner,new URLSearchParams(body));
  return new Response(null,{status:303,headers:{location,'cache-control':'private, no-store'}});
}
