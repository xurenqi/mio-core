import { remeExchange } from './reme-transport.mjs';
import { callRemeTask } from './reme-task-client.mjs';

const delay = () => new Promise(resolve => setTimeout(resolve, 350));
// Only new admissions; never adopt old queued or partially-cancelled work.
const prefix = 'auto-memory-v2-';
const question = '[YUEXI_AUTO_MEMORY_V1]';

async function nextRunKey(db, owner, id, key, step) {
  const base = key + '-' + step;
  const { results } = await db.prepare(
    "SELECT request_key,state,receipt_json FROM reme_runs WHERE owner=? AND job_id=? AND (request_key=? OR request_key LIKE ?)",
  ).bind(owner, id, base, base + '-busy-%').all();
  if (!results.length) return base;
  // An explicit busy response proves no dispatch. Every ambiguous stage is
  // observation-only; it must not acquire a fresh key or permit automatically.
  if (results.some(row => {
    if (row.state !== 'acknowledged') return true;
    try { return JSON.parse(row.receipt_json).state !== 'busy'; } catch { return true; }
  })) return null;
  return base + '-busy-' + results.length;
}

export async function runAutoMemory({ db, owner, secret, sourceTaskId=null, fetcher,
  clock=()=>Date.now()/1000, sleep=delay, delegate=false }) {
  const op = (name, args) => callRemeTask({
    db, owner, secret, name, args, enabled: true, internalChat: true, fetcher, clock,
  });
  if (delegate) {
    if (!sourceTaskId) return;
    const now = clock();
    const g = await db.prepare(
      'SELECT enabled,limited,expires,revision FROM yuexi_grants WHERE owner=?',
    ).bind(owner).first();
    if (!g || g.enabled !== 1 || (g.limited !== 0 && g.expires <= now)) {
      return { state: 'authorization_required' };
    }
    const end = Math.min(now + 300, g.limited === 0 ? Infinity : g.expires);
    return remeExchange({ owner, secret, fetcher, clock, phase: 'delegate_auto',
      grant: { active: true, epoch: g.revision + 1, expires: Math.min(now + 5, end) },
      payload: { request_key: prefix + sourceTaskId, scope: 'write',
        question: question + sourceTaskId, task_expires: end },
    });
  }
  const deadline = clock() + 25;
  try {
    if (sourceTaskId) {
      const task = await op('yuexi_task_submit', {
        request_key: prefix + sourceTaskId, scope: 'write', task: question + sourceTaskId,
      });
      if (['uncertain','authorization_required','request_key_conflict'].includes(task.state)) return task;
    }
    const { results } = await db.prepare(
      `SELECT t.job_id,t.request_key FROM reme_tasks t JOIN yuexi_grants g ON g.owner=t.owner
       WHERE t.owner=? AND t.request_key LIKE ? AND instr(t.question,?)=1 AND t.scope='write'
       AND t.job_id IS NOT NULL AND t.epoch=g.revision+1 AND g.enabled=1
       AND (g.limited=0 OR g.expires>?) AND t.state IN ('queued','running')
       AND NOT EXISTS(SELECT 1 FROM reme_runs r WHERE r.owner=t.owner AND r.job_id=t.job_id
                      AND r.state<>'acknowledged') ORDER BY t.rowid LIMIT 2`,
    ).bind(owner, prefix + '%', question, clock()).all();
    for (const { job_id: id, request_key: key } of results) {
      let task = await op('yuexi_task_status', { task_id: id });
      const dispatched = new Set();
      while (clock() < deadline && ['queued','running'].includes(task.state)) {
        if (task.state === 'queued') {
          if (task.waiting_for_permit !== true || !Number.isInteger(task.step) ||
              task.step < 0 || task.step >= 24 || dispatched.has(task.step)) return task;
          const requestKey = await nextRunKey(db, owner, id, key, task.step);
          if (!requestKey) return task;
          dispatched.add(task.step);
          const result = await op('yuexi_task_run', { task_id: id, request_key: requestKey });
          if (!['queued','running','done'].includes(result.state)) return result;
        }
        await sleep();
        task = await op('yuexi_task_status', { task_id: id });
      }
      // Keep task/cursor/receipts across time slices. A later authorized chat or
      // explicit task_run is a continuation opportunity, never a new task.
      if (['queued','running'].includes(task.state)) return task;
      if (task.state !== 'done') return task;
    }
  } catch {
    // Normal chat stays successful. Unknown outcomes are never replayed.
  }
}
