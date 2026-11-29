import { actor } from '../../../lib/control-server';
import { readMemoryLayer } from '../../../lib/memory-layer-server';
import { remeTaskTool } from '../../../lib/reme-task-server';

export const dynamic = 'force-dynamic';

const headers = {
  'content-type': 'text/html; charset=utf-8',
  'cache-control': 'private, no-store',
  'content-security-policy': "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
  'referrer-policy': 'no-referrer',
};

const escapeHtml = (value: unknown) => String(value ?? '').replace(/[&<>"']/g,
  character => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]!);
const count = (value: unknown) => typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
  ? value.toLocaleString('zh-CN') : '未报告';

function page(body: string, status = 200) {
  return new Response(`<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>月汐记忆与模型用量</title><style>
body{margin:0;padding:24px;background:#f4f6fb;color:#202438;font:16px/1.6 system-ui}
main{max-width:760px;margin:auto;padding:24px;background:white;border-radius:16px}
section{margin-block:24px}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f6fb;padding:16px;font:inherit}
label{display:block}input,button{font:inherit;padding:8px;margin-top:6px}input{max-width:90%}
.scroll{overflow-x:auto}table{border-collapse:collapse;white-space:nowrap}td,th{text-align:left;padding:8px;border-bottom:1px solid #d9deeb}
</style><main><a href="/yuexi">返回月汐授权</a><h1>记忆与模型用量</h1>${body}</main></html>`, { headers, status });
}

function usageTable(samples: unknown) {
  if (!Array.isArray(samples) || !samples.length) return '<p>该任务没有可显示的模型用量回执。</p>';
  const rows = samples.filter(item => item && typeof item === 'object').map(item => {
    const rate = typeof item.cache_hit_rate === 'number' && item.cache_hit_rate >= 0 && item.cache_hit_rate <= 1
      ? `${(item.cache_hit_rate * 100).toFixed(1)}%` : '未报告';
    const cost = typeof item.reported_cost === 'number' && Number.isFinite(item.reported_cost) &&
      item.reported_cost >= 0 && ['CNY', 'USD'].includes(item.cost_currency)
      ? `${item.reported_cost} ${item.cost_currency}` : '未报告';
    return `<tr><td>${escapeHtml(item.model || item.provider || '未知')}</td><td>${count(item.input)}</td><td>${count(item.output)}</td><td>${count(item.cache_hit)}</td><td>${count(item.cache_miss)}</td><td>${rate}</td><td>${cost}</td></tr>`;
  }).join('');
  return `<div class="scroll" tabindex="0" aria-label="模型用量表"><table><thead><tr>
<th>模型</th><th>输入</th><th>输出</th><th>缓存命中</th><th>缓存未命中</th><th>命中率</th><th>费用</th>
</tr></thead><tbody>${rows}</tbody></table></div>`;
}

export async function GET(request: Request) {
  let owner: string;
  try {
    owner = await actor(request);
  } catch {
    return page('<p>请先通过控制中心登录。</p>', 403);
  }
  const task = new URL(request.url).searchParams.get('task') ?? '';
  const validTask = /^[a-f0-9]{32}$/.test(task);
  const [note, memory, usage] = await Promise.allSettled([
    readMemoryLayer(owner, { layer: 'L3.3' }),
    readMemoryLayer(owner, { layer: 'L3.2' }),
    validTask ? remeTaskTool(request, 'yuexi_task_status', { task_id: task }) : Promise.resolve(null),
  ]);
  if ([note, memory].some(result => result.status === 'fulfilled' && result.value.state === 'authorization_required')) {
    return page('<p>请先完成月汐独立授权。</p>', 403);
  }
  const n = note.status === 'fulfilled' && note.value.state === 'done' ? note.value.data : null;
  const m = memory.status === 'fulfilled' && memory.value.state === 'done' ? memory.value.data : null;
  const receipt = usage.status === 'fulfilled' ? usage.value : null;
  const usageBody = task ? !validTask ? '<p>请输入有效的任务编号。</p>' :
    !receipt?.task_id ? '<p>无法读取该任务回执。</p>' : usageTable(receipt.model_usage) : '';
  return page(`<section><h2>L3.3 交接留言</h2>${n ? n.content
    ? `<p>修订 ${count(n.revision)} · 创建 ${escapeHtml(n.created_utc)} · 更新 ${escapeHtml(n.updated_utc)}</p><pre>${escapeHtml(n.content)}</pre>`
    : '<p>暂无留言。</p>' : '<p>暂时无法读取留言。</p>'}</section>
<section><h2>整理状态</h2>${m ? `<p>当前整理计量 ${count(m.tokens)} tokens · 整理阈值 ${count(m.hard_limit)} tokens</p>
<p>待维护 ${count(m.maintenance?.pending ?? 0)} · 部分完成 ${count(m.maintenance?.partial ?? 0)} · 等待模型 ${count(m.maintenance?.waiting_glm ?? 0)}</p>` : '<p>暂时无法读取整理状态。</p>'}</section>
<section><h2>任务模型用量</h2><form method="get"><label for="task">任务编号</label>
<input id="task" name="task" value="${escapeHtml(task.slice(0, 32))}" required maxlength="32" pattern="[a-f0-9]{32}"> <button>查询</button></form>${usageBody}</section>`);
}
