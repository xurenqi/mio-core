import { env } from 'cloudflare:workers';
import { remeExchange } from './reme-transport.mjs';

const conversationId = /^[A-Za-z0-9_-]{8,80}$/;

export async function readMemoryLayer(owner: string, args: unknown) {
  if (!args || typeof args !== 'object' || Array.isArray(args)) throw Error('invalid_arguments');
  const input = args as Record<string, unknown>;
  const layer = input.layer;
  if (typeof layer !== 'string' || !['L0', 'L1', 'L2', 'L3.1', 'L3.2', 'L3.3', 'L4'].includes(layer)) {
    throw Error('invalid_arguments');
  }
  const history = layer === 'L3.1' || layer === 'L4';
  if (Object.keys(input).some(key => key !== 'layer' && (!history || !['conversation', 'before'].includes(key)))) {
    throw Error('invalid_arguments');
  }
  const before = input.before ?? null;
  if (history && (typeof input.conversation !== 'string' || !conversationId.test(input.conversation) ||
      (before !== null && (layer !== 'L4' || !Number.isSafeInteger(before) || Number(before) < 1)))) {
    throw Error('invalid_arguments');
  }

  const bindings = env as typeof env & { MIO_YUEXI_SECRET?: string };
  if (!bindings.MIO_YUEXI_SECRET) throw Error('yuexi_unavailable');
  const grant = await bindings.DB!.prepare(
    'SELECT enabled,limited,expires,revision FROM yuexi_grants WHERE owner=?',
  ).bind(owner).first<{ enabled: number; limited: number; expires: number; revision: number }>();
  const now = Date.now() / 1000;
  if (!grant || grant.enabled !== 1 || (grant.limited !== 0 && grant.expires <= now)) {
    return { state: 'authorization_required' };
  }

  return remeExchange({
    owner,
    secret: bindings.MIO_YUEXI_SECRET,
    phase: 'memory_layer_read',
    payload: { layer_request: history ? { layer, conversation: input.conversation, before } : { layer } },
    grant: {
      active: true,
      epoch: grant.revision + 1,
      expires: Math.min(now + 5, grant.limited === 0 ? now + 5 : grant.expires),
    },
  });
}
