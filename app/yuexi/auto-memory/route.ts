import { env } from 'cloudflare:workers';
import { actor } from '../../../lib/control-server';
import { remeExchange } from '../../../lib/reme-transport.mjs';

export const dynamic = 'force-dynamic';

const origin = 'https://mio-core-control.xuren-qib.chatgpt.site';
const headers = {
  'content-type': 'text/html; charset=utf-8',
  'cache-control': 'private, no-store',
  // Keep the Origin header on same-origin form POSTs without sending cross-origin referrers.
  'referrer-policy': 'same-origin',
  'content-security-policy': "default-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
};

async function handle(request: Request) {
  try {
    const owner = await actor(request);
    let settings = null;
    if (request.method === 'POST') {
      if (request.headers.get('origin') !== origin) {
        return new Response('请从控制中心的自动日常记忆设置页提交。', { status: 403, headers });
      }
      if (request.headers.get('content-type')?.split(';')[0] !== 'application/x-www-form-urlencoded') {
        return new Response('表单格式无效。', { status: 415, headers });
      }
      const body = await request.text();
      if (body.length > 96) return new Response('输入过长', { status: 400, headers });
      const form = new URLSearchParams(body);
      const enabled = form.get('enabled');
      const revision = form.get('revision');
      if ([...form].length !== 2 || !revision || !/^\d{1,12}$/.test(revision) ||
          (enabled !== 'true' && enabled !== 'false')) {
        return new Response('表单无效', { status: 400, headers });
      }
      settings = { enabled: enabled === 'true', expected_revision: Number(revision) };
    }
    const bindings = env as typeof env & { MIO_YUEXI_SECRET?: string };
    const grant = await bindings.DB!.prepare(
      'SELECT enabled,limited,expires,revision FROM yuexi_grants WHERE owner=?',
    ).bind(owner).first<{ enabled: number; limited: number; expires: number; revision: number }>();
    const now = Date.now() / 1000;
    if (!grant || grant.enabled !== 1 || (grant.limited !== 0 && grant.expires <= now)) {
      return new Response('<a href="/yuexi">请先完成月汐独立授权</a>', { status: 403, headers });
    }
    const result = await remeExchange({
      owner,
      secret: bindings.MIO_YUEXI_SECRET,
      phase: 'auto_memory_settings',
      payload: { settings },
      grant: {
        active: true,
        epoch: grant.revision + 1,
        expires: Math.min(now + 5, grant.limited === 0 ? now + 5 : grant.expires),
      },
    });
    const current = result.settings;
    if (result.state !== 'done' || typeof current?.enabled !== 'boolean' ||
        !Number.isSafeInteger(current.revision)) {
      throw new Error('invalid settings receipt');
    }
    if (settings) {
      return new Response(null, {
        status: 303,
        headers: { location: origin + '/yuexi/auto-memory', 'cache-control': 'no-store' },
      });
    }
    return new Response(`<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>月汐自动日常记忆</title>
<main><a href="/yuexi">返回月汐授权</a><h1>自动日常记忆</h1>
<p>当前${current.enabled ? '已开启' : '已关闭'}。</p>
<p>开启后，只有授权期间的新对话可用于自动记忆。更换月汐授权后需重新开启。</p>
<form method="post">
<input type="hidden" name="revision" value="${current.revision}">
<button type="submit" name="enabled" value="${!current.enabled}">${current.enabled ? '关闭' : '开启'}自动日常记忆</button>
</form></main></html>`, { headers });
  } catch {
    return new Response('无法读取或保存设置。请重新打开页面确认当前状态。', { status: 503, headers });
  }
}

export const GET = handle;
export const POST = handle;
