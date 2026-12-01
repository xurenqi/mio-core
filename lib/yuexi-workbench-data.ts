import { env } from 'cloudflare:workers';
import { cognitionAdmin } from './cognition-admin';
import { remeExchange } from './reme-transport.mjs';

export async function workbenchData(owner: string, input: Record<string, unknown>) {
  if (['L0', 'L1', 'L2', 'L3.3'].includes(String(input.layer))) return cognitionAdmin(owner, input);
  const bindings = env as typeof env & { MIO_YUEXI_SECRET?: string };
  const grant = await bindings.DB!.prepare(
    'SELECT enabled,limited,expires,revision FROM yuexi_grants WHERE owner=?',
  ).bind(owner).first<{enabled:number; limited:number; expires:number; revision:number}>();
  const now = Date.now() / 1000;
  if (!grant || grant.enabled !== 1 || (grant.limited !== 0 && grant.expires <= now)) {
    return {state: 'authorization_required'};
  }
  return remeExchange({
    owner, secret: bindings.MIO_YUEXI_SECRET, phase:'cognition_admin',
    payload:{admin_request:input},
    grant:{active:true,epoch:grant.revision+1,expires:Math.min(now+5,grant.limited===0?now+5:grant.expires)},
  });
}
