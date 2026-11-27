import { env } from 'cloudflare:workers';
import { actor } from '../../../lib/control-server';
import { remeExchange } from '../../../lib/reme-transport.mjs';

export const dynamic = 'force-dynamic';
const origin = 'https://mio-core-control.xuren-qib.chatgpt.site';
const path = '/yuexi/models';
const titles = { reasoning: '主推理', review: '记忆审核', compression: '上下文压缩' };
const headers = {
  'content-type': 'text/html; charset=utf-8',
  'cache-control': 'private, no-store',
  'referrer-policy': 'same-origin',
  'content-security-policy': "default-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'; style-src 'unsafe-inline'",
};
const escape = (value: unknown) => String(value ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
type Role = keyof typeof titles;
type Profile = { configured: boolean; managed: boolean; base_url?: string; model?: string; protocol?: string };

async function exchange(owner: string, roleRequest: Record<string, unknown>) {
  const bindings = env as typeof env & { MIO_YUEXI_SECRET?: string };
  const grant = await bindings.DB!.prepare('SELECT enabled,limited,expires,revision FROM yuexi_grants WHERE owner=?')
    .bind(owner).first<{ enabled: number; limited: number; expires: number; revision: number }>();
  const now = Date.now() / 1000;
  if (!grant || grant.enabled !== 1 || (grant.limited !== 0 && grant.expires <= now)) {
    return { state: 'authorization_required' };
  }
  return remeExchange({
    owner, secret: bindings.MIO_YUEXI_SECRET, phase: 'model_role_settings',
    payload: { role_request: roleRequest },
    grant: { epoch: grant.revision + 1, active: true,
      expires: Math.min(now + 5, grant.limited === 0 ? now + 5 : grant.expires) },
  });
}

function cards(roles: Record<Role, Profile>) {
  return (Object.keys(titles) as Role[]).map(role => {
    const p = roles[role];
    return `<section><h2>${titles[role]}</h2><p>${p.managed ? '使用页面配置' : p.configured ? '使用管理员配置' : '沿用现有默认配置'}</p>
<form method="post"><input type="hidden" name="role" value="${role}">
<label>API 基址<input type="url" name="base_url" maxlength="300" value="${escape(p.base_url)}" required placeholder="https://api.openai.com/v1"></label>
<label>模型名称<input name="model" maxlength="128" value="${escape(p.model)}" required></label>
<label>协议<select name="protocol"><option value="openai_chat">OpenAI Chat 兼容</option><option value="deepseek_chat"${p.protocol === 'deepseek_chat' ? ' selected' : ''}>DeepSeek Chat</option></select></label>
<label>API Key<input type="password" name="key" maxlength="2048" autocomplete="new-password"></label>
<p>页面配置的基址未变时，留空保留已保存的密钥。更换基址需要填写对应密钥。</p>
<button name="action" value="save">保存${titles[role]}</button></form>
<form method="post"><input type="hidden" name="role" value="${role}">
<button name="action" value="test"${p.configured ? '' : ' disabled'}>测试已保存配置</button>
${p.managed ? '<button name="action" value="reset">恢复原配置</button>' : ''}</form></section>`;
  }).join('');
}

function response(body: string, status = 200) {
  return new Response(`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>月汐模型设置</title>
<style>body{font:16px/1.55 system-ui;margin:24px;background:#f4f6fb;color:#202438}main{max-width:960px;margin:auto}div{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:16px}section{background:white;padding:18px;border-radius:12px}label{display:block;margin:10px 0}input,select,button{font:inherit;padding:7px}input,select{display:block;box-sizing:border-box;width:100%}button{margin:8px 5px 0 0}p{overflow-wrap:anywhere}</style>
<main><a href="/yuexi/context">上下文与旧版 GLM 设置</a><h1>模型角色设置</h1>${body}</main></html>`, { status, headers });
}

export async function GET(request: Request) {
  try {
    const owner = await actor(request);
    const result = await exchange(owner, { action: 'read' });
    if (result.state !== 'done') return response('请先完成月汐独立授权。', 403);
    return response('<p>测试只发送合成内容。API 基址须为已批准的 HTTPS 服务。</p><div>' + cards(result.roles) + '</div>');
  } catch {
    return response('暂时无法读取设置。', 503);
  }
}

export async function POST(request: Request) {
  try {
    const owner = await actor(request);
    if (request.headers.get('origin') !== origin) return response('请从控制中心的模型设置页提交。', 403);
    if (request.headers.get('content-type')?.split(';')[0] !== 'application/x-www-form-urlencoded') {
      return response('表单格式无效。', 415);
    }
    const body = await request.text();
    if (body.length > 7200) return response('表单过长。', 400);
    const form = new URLSearchParams(body);
    const action = form.get('action');
    const role = form.get('role');
    const keys = action === 'save' ? ['action', 'role', 'base_url', 'model', 'protocol', 'key'] : ['action', 'role'];
    if (!role || !Object.hasOwn(titles, role) || !action || !['save', 'test', 'reset'].includes(action)
        || Array.from(form).length !== keys.length || keys.some(key => form.getAll(key).length !== 1)) {
      return response('表单无效。', 400);
    }

    const result = await exchange(owner, Object.fromEntries(form));
    if (result.state === 'authorization_required') return response('请先完成月汐独立授权。', 403);
    if (action !== 'test' && result.state === 'done') {
      // Browser navigation never reuses the secret-bearing POST body.
      return new Response(null, { status: 303, headers: { ...headers, location: origin + path } });
    }
    const messages: Record<string, string> = {
      done: '连接和能力测试通过。',
      invalid_settings: '保存失败。请核对基址、模型、协议和密钥。',
      not_configured: '请先保存该角色的连接。',
      capability_check_failed: '连接有响应，但模型未通过该角色的能力测试。',
      connection_failed: '连接测试失败。',
      expired: '连接测试许可已到期。请重新提交。',
    };
    const status = result.http_status;
    return response(`<p>${escape(messages[result.state] ?? '无法完成操作。')}${Number.isInteger(status) ? ' HTTP ' + status : ''}</p><a href="${path}">返回模型设置</a>`,
      result.state === 'done' ? 200 : 400);
  } catch {
    return response('配置验证失败或服务暂不可用。', 503);
  }
}
