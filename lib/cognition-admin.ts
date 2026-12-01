import { env } from 'cloudflare:workers';
import { remeExchange } from './reme-transport.mjs';

export const L1_MAX_LENGTH = 1000;

const layers = ['L0', 'L1', 'L2', 'L3.3'];

const operations = {
  read: [], history: [], diff: ['entry_id'],
  replace: ['content', 'expected_revision', 'reason'],
  rollback: ['entry_id', 'expected_revision', 'reason'],
  discard: ['expected_revision', 'reason'],
  restore: ['version', 'expected_revision', 'reason'],
} as const;

export const cognitionAdminTool = {
  name: 'yuexi_cognition_admin',
  description: '所有者专用。按用户明确指示管理月汐 L0、L1、L2、L3.3。修改需填写读取到的版本及原因。replace 可创建 L2。rollback 恢复该记录修改前的内容。',
  inputSchema: {
    type: 'object', additionalProperties: false, required: ['layer', 'action'],
    allOf: [{
      if: { properties: { layer: { const: 'L1' } }, required: ['layer'] },
      then: { properties: { content: { maxLength: L1_MAX_LENGTH } } },
    }],
    properties: {
      layer: { enum: layers },
      action: { enum: Object.keys(operations) },
      content: { type: 'string', maxLength: 2300 },
      expected_revision: { type: 'string', pattern: '^([a-f0-9]{64}|missing)$' },
      reason: { type: 'string', minLength: 1, maxLength: 200 },
      entry_id: { type: 'integer', minimum: 1 },
      version: { type: 'string', pattern: '^[a-f0-9]{32}$' },
    },
  },
};

export async function cognitionAdmin(owner: string, input: unknown) {
  if (input === null || typeof input !== 'object' || Array.isArray(input)) throw Error('invalid_arguments');
  const payload = input as Record<string, unknown>;
  const { layer, action } = payload;
  if (!layers.includes(String(layer)) || typeof action !== 'string' || !Object.hasOwn(operations, action)) {
    throw Error('invalid_arguments');
  }
  if (layer === 'L3.3' && !['read', 'history', 'replace', 'rollback', 'discard'].includes(action)) {
    throw Error('invalid_arguments');
  }
  const fields = ['layer', 'action', ...operations[action as keyof typeof operations]];
  if (Object.keys(payload).length !== fields.length || fields.some(field => !Object.hasOwn(payload, field))) {
    throw Error('invalid_arguments');
  }
  if (layer === 'L1' && action === 'replace' &&
      (typeof payload.content !== 'string' || [...payload.content].length > L1_MAX_LENGTH)) {
    throw Error('invalid_arguments');
  }
  const bindings = env as typeof env & { MIO_YUEXI_SECRET?: string };
  const row = await bindings.DB!.prepare(
    'SELECT enabled,limited,expires,revision FROM yuexi_grants WHERE owner=?',
  ).bind(owner).first<{enabled: number; limited: number; expires: number; revision: number}>();
  const now = Date.now() / 1000;
  if (!row || row.enabled !== 1 || (row.limited !== 0 && row.expires <= now)) {
    return { state: 'authorization_required' };
  }
  const result = await remeExchange({
    owner, secret: bindings.MIO_YUEXI_SECRET, phase: 'cognition_admin', payload: { admin_request: payload },
    grant: { active: true, epoch: row.revision + 1, expires: Math.min(now + 5, row.limited === 0 ? now + 5 : row.expires) },
  });
  return { ...result, answer: JSON.stringify(result) };
}
