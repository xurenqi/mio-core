import { env } from 'cloudflare:workers';
import { remeExchange } from './reme-transport.mjs';

export const idleFields = [
  ['interval_seconds', '唤醒间隔（秒）', 60, 604800],
  ['ds_daily', 'DeepSeek 每日调用上限', 1, 500],
  ['qwen_daily', '千问每日调用上限', 1, 500],
  ['per_task', '单次任务调用上限', 1, 20],
] as const;

export async function idleCognitionSettings(owner: string, update: unknown = null) {
  if (update !== null) {
    if (typeof update !== 'object' || Array.isArray(update) || Object.keys(update).length === 0) {
      throw Error('invalid_arguments');
    }
    for (const [key, value] of Object.entries(update)) {
      if (key === 'enabled' && typeof value === 'boolean') continue;
      const field = idleFields.find(([name]) => name === key);
      if (!field || !Number.isSafeInteger(value) || value < field[2] || value > field[3]) {
        throw Error('invalid_arguments');
      }
    }
  }
  const bindings = env as typeof env & { MIO_YUEXI_SECRET?: string };
  const grant = await bindings.DB!.prepare(
    'SELECT enabled,limited,expires,revision FROM yuexi_grants WHERE owner=?',
  ).bind(owner).first<{ enabled: number; limited: number; expires: number; revision: number }>();
  const now = Date.now() / 1000;
  if (!grant || grant.enabled !== 1 || (grant.limited !== 0 && grant.expires <= now)) {
    return { state: 'authorization_required' } as const;
  }
  const result = await remeExchange({
    owner, secret: bindings.MIO_YUEXI_SECRET, phase: 'idle_cognition_settings', payload: { settings: update },
    grant: { active: true, epoch: grant.revision + 1, expires: Math.min(now + 5, grant.limited === 0 ? now + 5 : grant.expires) },
  });
  const current = result.settings;
  if (result.state !== 'done' || typeof current?.enabled !== 'boolean' ||
      idleFields.some(([field, , low, high]) => !Number.isSafeInteger(current[field]) || current[field] < low || current[field] > high)) {
    throw Error('invalid_settings_receipt');
  }
  return { state: 'done', settings: current } as const;
}
