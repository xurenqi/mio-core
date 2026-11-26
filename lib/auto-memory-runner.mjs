import { callRemeTask } from './reme-task-client.mjs';

const delay = () => new Promise(resolve => setTimeout(resolve, 350));

export async function runAutoMemory({ db, owner, secret, sourceTaskId, fetcher, clock }) {
  const op = (name, args) => callRemeTask({
    db, owner, secret, name, args, enabled: true, internalChat: true, fetcher, clock,
  });
  const key = 'auto-memory-' + sourceTaskId;
  const dispatched = new Set();
  try {
    let task = await op('yuexi_task_submit', {
      request_key: key, scope: 'write', task: '[YUEXI_AUTO_MEMORY_V1]' + sourceTaskId,
    });
    const id = task.task_id;
    if (!id) return;
    const deadline = clock() + 25;
    while (clock() < deadline && ['queued', 'running'].includes(task.state)) {
      if (task.state === 'queued' && Number.isInteger(task.step) && !dispatched.has(task.step)) {
        dispatched.add(task.step);
        const result = await op('yuexi_task_run', {
          task_id: id, request_key: key + '-' + task.step,
        });
        if (!['queued', 'running', 'done'].includes(result.state)) break;
      }
      await delay();
      task = await op('yuexi_task_status', { task_id: id });
    }
    if (task.state === 'queued') {
      await op('yuexi_task_cancel', { task_id: id, request_key: key + '-stop' });
    }
  } catch {
    // The background job must not fail a successful chat or retry an ambiguous action.
  }
}
