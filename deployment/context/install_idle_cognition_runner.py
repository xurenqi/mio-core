"""Admit and run opt-in idle tasks through the original signed queue."""

from pathlib import Path

from install_auto_memory import APP, once
import install_memory_maintenance as release

HERE = Path(__file__).resolve().parent


def patches():
    gateway = APP / "reme_gateway.py"
    anchor = "  if phase=='submit':\n"
    gateway_source = once(gateway.read_text(), anchor, anchor + """   from cognition_idle_budget import QUESTION as IDLE_QUESTION,wake
   if e['question']==IDLE_QUESTION:
    return wake(q,owner,e)
""")
    execute = APP / "reme_execution.py"
    source = once(execute.read_text(), "   model_phase='provider'\n", """   if state.get('idle_cognition'):
    from cognition_idle_budget import activity,reserve_call
    with q.tx():
     q.auth(owner,r['scope'],r['epoch'])
     if activity(q,owner)[1] or time.time()>=permit['expires']:
      raise Denied('idle dispatch no longer permitted')
     if not reserve_call(owner,state['idle_cognition'],jid,r['epoch'],'ds',now=time.time()):
      raise Denied('idle model quota unavailable')
   model_phase='provider'
""")
    source = once(source, "MODEL_LIMIT=threading.BoundedSemaphore(1)",
                  "MODEL_LIMIT=threading.BoundedSemaphore(1)\nIDLE_LIMIT=threading.BoundedSemaphore(1)")
    source = once(source, "model_reserved=False):", "model_reserved=False,worker_limit=LIMIT):")
    before, launch = source.split("\ndef launch(q,owner,e,core_token):", 1)
    before = once(before, "  LIMIT.release()", "  worker_limit.release()")
    launch = once(launch, "\n if not LIMIT.acquire(blocking=False):", """
 idle=bool(q.data(e['task_id']).get('idle_cognition'))
 worker_limit=IDLE_LIMIT if idle else LIMIT
 if not worker_limit.acquire(blocking=False):""")
    launch = once(launch, "if q.data(e['task_id'])['kind'] in ", "if not idle and q.data(e['task_id'])['kind'] in ")
    launch = launch.replace("LIMIT.release()", "worker_limit.release()").replace("MODEL_worker_limit.release()", "MODEL_LIMIT.release()")
    launch = once(launch, "kwargs={'model_reserved':reserved}", "kwargs={'model_reserved':reserved,'worker_limit':worker_limit}")
    source = before + "\ndef launch(q,owner,e,core_token):" + launch
    signed = APP / "signed_mcp.py"
    source_signed = once(signed.read_text(), '    data = {"messages": state["messages"], "scope": scope}\n',
        '''    data = {"messages": state["messages"], "scope": scope}
    if state.get("idle_cognition"):
        return dict(data, mcp_tools=[])
''')
    return {gateway: gateway_source, execute: source, signed: source_signed,
            APP / "cognition_idle_budget.py": (HERE / "cognition_idle_budget.py").read_text()}


if __name__ == "__main__":
    release.patches = patches
    release.BACKUP = APP.parent / "idle-cognition-runner-backup"
    release.main()
