import { actor } from '../../../lib/control-server';
import { idleCognitionSettings, idleFields as fields } from '../../../lib/idle-cognition-settings';

export const dynamic = 'force-dynamic';

const origin = 'https://mio-core-control.xuren-qib.chatgpt.site';
const headers = {
  'content-type': 'text/html; charset=utf-8',
  'cache-control': 'private, no-store',
  'referrer-policy': 'same-origin',
  'content-security-policy': "default-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
};
async function handle(request: Request) {
  try {
    const owner = await actor(request);
    let settings = null;
    if (request.method === 'POST') {
      if (request.headers.get('origin') !== origin) return new Response('表单来源无效', { status: 403, headers });
      if (request.headers.get('content-type')?.split(';')[0] !== 'application/x-www-form-urlencoded') {
        return new Response('表单格式无效', { status: 415, headers });
      }
      const raw = await request.text();
      if (raw.length > 256) return new Response('表单过长', { status: 400, headers });
      const form = new URLSearchParams(raw);
      const enabled = form.get('enabled');
      if ([...form].length !== fields.length + 1 || (enabled !== 'true' && enabled !== 'false')) {
        return new Response('表单无效', { status: 400, headers });
      }
      settings = { enabled: enabled === 'true' } as Record<string, boolean | number>;
      for (const [field, , low, high] of fields) {
        const value = form.get(field);
        if (!value || !/^\d{1,6}$/.test(value) || Number(value) < low || Number(value) > high) {
          return new Response('间隔或额度超出范围', { status: 400, headers });
        }
        settings[field] = Number(value);
      }
    }

    const result = await idleCognitionSettings(owner, settings);
    if (result.state === 'authorization_required') {
      return new Response('<a href="/yuexi">请先完成月汐独立授权</a>', { status: 403, headers });
    }
    const current = result.settings;
    if (settings) return new Response(null, { status: 303, headers: { location: origin + '/yuexi/idle', 'cache-control': 'no-store' } });
    return new Response(`<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>月汐空闲自主思考</title>
<main><a href="/yuexi">返回月汐授权</a><h1>空闲自主思考</h1>
<form method="post"><p><label for="enabled">开关</label>
<select id="enabled" name="enabled"><option value="false">关闭</option><option value="true"${current.enabled ? ' selected' : ''}>开启</option></select></p>
${fields.map(([field, label, low, high]) => `<p><label for="${field}">${label}</label>
<input id="${field}" name="${field}" type="number" required min="${low}" max="${high}" value="${current[field]}"></p>`).join('')}
<button type="submit">保存设置</button></form></main></html>`, { headers });
  } catch {
    return new Response('无法读取或保存设置，请重试。', { status: 503, headers });
  }
}

export const GET = handle;
export const POST = handle;
