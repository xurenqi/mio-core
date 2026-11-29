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
const layerNames = [
  ['L0', '核心规则'], ['L1', '身份设定'], ['L2', '长期认知'], ['L3.1', '近期对话'],
  ['L3.2', '整理状态'], ['L3.3', '自留留言'], ['L4', '完整档案'],
] as const;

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

function usageTable(samples: unknown) {
  if (!Array.isArray(samples) || !samples.length) return '<p>该任务没有可显示的模型用量回执。</p>';
  const rows = samples.filter(item => item && typeof item === 'object').map(item => {
    const rate = typeof item.cache_hit_rate === 'number' && item.cache_hit_rate >= 0 && item.cache_hit_rate <= 1
      ? `${(item.cache_hit_rate * 100).toFixed(1)}%` : '未报告';
    const cost = typeof item.reported_cost === 'number' && Number.isFinite(item.reported_cost) &&
      item.reported_cost >= 0 && ['CNY', 'USD'].includes(item.cost_currency)
      ? `${item.reported_cost} ${item.cost_currency}` : '未报告';
    return `<tr><td>${esc(item.model || item.provider || '未知')}</td><td>${count(item.input)}</td><td>${count(item.output)}</td><td>${count(item.cache_hit)}</td><td>${count(item.cache_miss)}</td><td>${rate}</td><td>${cost}</td></tr>`;
  }).join('');
  return `<div class="tablewrap" tabindex="0" aria-label="模型用量表"><table><thead><tr>
<th>模型</th><th>输入</th><th>输出</th><th>命中</th><th>未命中</th><th>命中率</th><th>费用</th>
</tr></thead><tbody>${rows}</tbody></table></div>`;
}

const usageForm = (task = '') => `<form method="get" action="/yuexi/memory"><input type="hidden" name="view" value="usage">
<label>任务编号<input name="task" value="${esc(task.slice(0, 32))}" required maxlength="32" pattern="[a-f0-9]{32}"></label>
<button>查询用量</button></form>`;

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
    const valid = /^[a-f0-9]{32}$/.test(task);
    const receipt = valid ? await observe(remeTaskTool(request, 'yuexi_task_status', { task_id: task })) : null;
    const body = !task ? '<p>输入已有任务编号以查看供应商返回的实际用量。</p>' :
      !valid ? '<p>请输入有效的任务编号。</p>' :
      receipt?.task_id ? usageTable(receipt.model_usage) : stateMessage(receipt);
    const sample = Array.isArray(receipt?.model_usage) ? receipt.model_usage.at(-1) : null;
    const hitRate = sample?.cache_hit_rate;
    const cache = typeof hitRate === 'number' && hitRate >= 0 && hitRate <= 1
      ? `<div class="big">${(100 * hitRate).toFixed(1)} <span>% 命中</span></div>
<meter min="0" max="1" value="${hitRate}" aria-label="模型缓存命中率"></meter>` : '<p>缓存命中率未报告。</p>';
    const metrics = sample ? `<div class="grid">
${panel('末次调用缓存', cache + `<div class="stats"><div><strong>${count(sample.cache_hit)}</strong><small>命中</small></div>
<div><strong>${count(sample.cache_miss)}</strong><small>未命中</small></div></div>`)}
${panel('末次调用用量', `<div class="big">${count(sample.input)} <span>输入 tokens</span></div>
<p class="metric-label">${esc(sample.model || sample.provider || '未知模型')} · 输出 ${count(sample.output)} tokens</p>`)}
</div>` : '';
    return workbenchPage(tab, metrics + `<div class="${sample ? 'wide' : ''}">${panel('任务用量回执', usageForm(task) + body)}</div>`,
      responseStatus(receipt));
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
    const selected = layerNames.find(([name]) => name === query.get('layer'))?.[0];
    const conversation = query.get('conversation') ?? '';
    const history = selected === 'L3.1' || selected === 'L4';
    const before = selected === 'L4' && query.has('before') ? Number(query.get('before')) : undefined;
    const target = navigation('memory');
    const result = selected && (!history || conversation)
      ? await observe(readMemoryLayer(owner, history ? { layer: selected, conversation, before } : { layer: selected })) : null;
    const rows = layerNames.map(([id, title]) =>
      `<div class="layer"><span class="layer-id">${id}</span><strong>${title}</strong><a class="link" href="${target}&amp;layer=${id}#layer-detail">查看</a></div>`).join('');
    const historyForm = history ? `<form action="/yuexi/memory" method="get">
<input type="hidden" name="view" value="memory"><input type="hidden" name="layer" value="${selected}">
<label>会话编号<input name="conversation" value="${esc(conversation.slice(0, 80))}" pattern="[A-Za-z0-9_\\-]{8,80}" required maxlength="80"></label>
<button>读取</button></form>` : '';
    const data = result?.state === 'done' ? result.data : null;
    const detail = selected === 'L3.2' ? maintenance(result) : selected === 'L3.3' ? handoff(result) :
      data ? history ? (Array.isArray(data.turns) && data.turns.length ? data.turns.map((turn: Record<string, unknown>) =>
        `<details class="line-row"><summary>${esc(turn.time ?? turn.created_utc ?? turn.created ?? turn.id ?? '历史记录')}</summary>
<pre>${esc([turn.user, turn.assistant, turn.note].filter(value => typeof value === 'string' && value).join('\n\n'))}</pre></details>`
      ).join('') : '<p>暂无记录。</p>') : `<pre>${esc(data.text)}</pre>` :
        history && !conversation ? '<p>输入会话编号后读取。</p>' : stateMessage(result);
    const next = data?.next_before;
    const pager = selected === 'L4' && number(next) && next > 0
      ? `<p><a class="link" href="${target}&amp;layer=L4&amp;conversation=${encodeURIComponent(conversation)}&amp;before=${next}#layer-detail">较早记录</a></p>` : '';
    return workbenchPage(tab, `<article class="panel layers">${rows}</article>${selected ?
      `<div class="wide" id="layer-detail">${panel(selected + ' · ' + layerNames.find(([id]) => id === selected)![1], historyForm + detail + pager)}</div>` : ''}`, responseStatus(result));
  }

  const [memory, note] = await Promise.all([
    observe(readMemoryLayer(owner, { layer: 'L3.2' })),
    observe(readMemoryLayer(owner, { layer: 'L3.3' })),
  ]);
  return workbenchPage(tab, `<div class="grid">${panel('记忆整理', maintenance(memory), navigation('memory'), '查看分层')}
${panel('缓存与用量', usageForm() + '<p>按任务查看输入、输出、缓存命中与供应商费用。</p>')}</div>
<div class="sections">${panel('留给下一次的自己', handoff(note), navigation('memory') + '&amp;layer=L3.3#layer-detail', 'L3.3')}
${panel('自主活动', '<div class="line-row"><a href="/yuexi/idle">空闲自主思考</a></div><div class="line-row"><a href="/yuexi/reminders">提醒回执</a></div>', navigation('activity'), '查看活动')}</div>`, responseStatus(memory, note));
}
