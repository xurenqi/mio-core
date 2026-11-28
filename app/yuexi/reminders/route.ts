import { env, waitUntil } from 'cloudflare:workers';
import { actor } from '../../../lib/control-server';
import { scheduleEvents, tickYuexiSchedule } from '../../../lib/yuexi-schedule.mjs';

export const dynamic = 'force-dynamic';
const headers = {
  'content-type': 'text/html; charset=utf-8',
  'cache-control': 'private, no-store',
  'content-security-policy': "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
};

const escaped = (text: string) => text.replace(/[&<>]/g, ch => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;' })[ch]!);

export async function GET(request: Request) {
  try {
    const owner = await actor(request);
    const bindings = env as typeof env & { MIO_YUEXI_SECRET?: string };
    if (!bindings.DB || !bindings.MIO_YUEXI_SECRET) throw Error('schedule_unavailable');
    const args = { db: bindings.DB, owner, secret: bindings.MIO_YUEXI_SECRET };
    const receipt = await scheduleEvents(args);
    if (receipt.state === 'authorization_required') {
      return new Response('<a href="/yuexi">请先完成月汐独立授权</a>', { status: 403, headers });
    }
    if (receipt.state !== 'done' || !Array.isArray(receipt.items)) throw Error('invalid reminder receipt');
    const rows = receipt.items.map((entry: Record<string, unknown>) => {
      const field = (key: string) => escaped(typeof entry[key] === 'string' ? entry[key] as string : '');
      return `<li><h2>${field('subject')}</h2><p>${field('description')}</p>
<p>计划时间 ${field('scheduled_at')} · 执行时间 ${field('fired_at')}${entry.acknowledged_at ? ' · 已确认' : ''}</p></li>`;
    }).join('');
    waitUntil(tickYuexiSchedule(args));
    return new Response(`<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="refresh" content="30">
<title>月汐提醒回执</title><main><a href="/yuexi">返回月汐授权</a><h1>提醒回执</h1>
<p>页面每 30 秒检查一次。此处显示定时规则的执行回执。</p>
${rows ? `<ul>${rows}</ul>` : '<p>暂无提醒回执。</p>'}</main></html>`, { headers });
  } catch {
    return new Response('暂时无法读取提醒回执。', { status: 503, headers });
  }
}
