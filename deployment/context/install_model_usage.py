"""Propagate provider usage through the production planner and signed task receipts."""

from pathlib import Path
import subprocess
import sys

from install_auto_memory import APP, once
import install_memory_maintenance as release

HERE = Path(__file__).resolve().parent


def patches():
    planner = APP / "reme_planner.py"
    planner_source = once(planner.read_text(),
        "    result=send(request);choice=result['choices'][0]",
        """    from time import monotonic
    from model_usage import sample
    started=monotonic()
    result=send(request);choice=result['choices'][0]
    meter=sample('reasoning',result.get('usage'),round((monotonic()-started)*1000),model)""")
    planner_source = once(planner_source,
        "return {'message':choice['message'],'finish_reason':choice['finish_reason']}",
        "return {'message':choice['message'],'finish_reason':choice['finish_reason'],'model_usage':meter}")

    roles = APP / "model_roles.py"
    role_source = once(roles.read_text(),
        "    result = response_for(role, {",
        """    from model_usage import record, sample
    started = monotonic()
    profile = roles().get(role)
    result = response_for(role, {""")
    role_source = once(role_source,
        '    choice = result["choices"][0]\n    if choice["finish_reason"]',
        '''    record(sample(role, result.get("usage"), round((monotonic() - started) * 1000),
                  profile.get("model") if profile else None))
    choice = result["choices"][0]
    if choice["finish_reason"]''')

    execute = APP / "reme_execution.py"
    execution = once(execute.read_text(), " model_phase=None\n", """ from model_usage import receipts
 model_samples=[]
 receipt_context=receipts.set(model_samples)
 usage_stage=None
 model_phase=None
""")
    execution = once(execution, "  if time.time()>=permit['expires']:raise Denied('lease expired before action')",
        "  usage_stage=state['kind']\n  if time.time()>=permit['expires']:raise Denied('lease expired before action')")
    execution = once(execution, "   model_phase='validate'\n", """   if isinstance(result,dict) and isinstance(result.get('model_usage'),dict):
    model_samples.append(result['model_usage'])
   model_phase='validate'
""")
    execution = once(execution, " finally:\n  q.db.close()", """ finally:
  receipts.reset(receipt_context)
  try:
   if model_samples:
    with q.tx():
     data=q.data(jid)
     ledger=data.setdefault('model_usage',[])
     ledger.extend(dict(entry,stage=usage_stage) for entry in model_samples)
     q.save_data(jid,data)
  except Exception as error:
   print('model usage persistence failed: '+type(error).__name__)
  finally:
   q.db.close()""")
    runtime = APP / "reme_runtime.py"
    runtime_source = once(runtime.read_text(), "model_failure=data.get('model_failure'),",
        "model_failure=data.get('model_failure'),model_usage=data.get('model_usage',[]),")
    return {planner: planner_source, roles: role_source, execute: execution,
            runtime: runtime_source, APP / "model_usage.py": (HERE / "model_usage.py").read_text()}


if __name__ == "__main__":
    release.patches = patches
    release.BACKUP = APP.parent / "model-usage-backup"
    release.main()
    if "--check" not in sys.argv:
        subprocess.run(["systemctl", "restart", "yuexi-core.service"], check=True)
