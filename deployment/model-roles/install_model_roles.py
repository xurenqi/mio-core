"""Install independent role routing without replacing default providers or guard paths."""

from pathlib import Path

from install_auto_memory import APP, once
import install_memory_maintenance as release

HERE = Path(__file__).resolve().parent


def patches():
    worker = (APP / "reme_execution.py").read_text()
    anchor = "   if model_caller:result=model_caller(payload)\n   else:\n"
    worker = once(worker, anchor, """   from model_roles import plan as configured_plan
   result=configured_plan(payload) if not model_caller else model_caller(payload)
   if result is None:
""")

    context = (APP / "context_model.py").read_text()
    anchor = "def glm_json(messages, *, max_tokens):\n"
    context = once(context, anchor, """def review_ready():
 from model_roles import available
 return available('review') or public_settings()['glm_enabled']

def glm_json(messages, *, max_tokens):
 from model_roles import available,structured
 if available('review'):
  return structured('review',messages,max_tokens=max_tokens)
 return legacy_glm_json(messages,max_tokens=max_tokens)

def legacy_glm_json(messages, *, max_tokens):
""")
    anchor = "def provider(caller,payload):\n"
    context = once(context, anchor, anchor + """ from model_roles import available,structured
 if available('compression'):
  messages=[{'role':'system','content':'Summarize historical evidence only. Return a JSON object matching this schema: '+json.dumps(payload['schema'])},*payload['messages']]
  return structured('compression',messages,max_tokens=512)
""")
    context = once(context, "  return glm_json(messages,max_tokens=512)",
                   "  return legacy_glm_json(messages,max_tokens=512)")
    files = {
        APP / "reme_execution.py": worker,
        APP / "context_model.py": context,
        APP / "model_roles.py": (HERE / "model_roles.py").read_text(),
        APP / "model_role_config.py": (HERE / "model_role_config.py").read_text(),
    }

    for name in (
        "memory_change_review.py", "memory_change_job.py", "memory_maintenance_plan.py",
        "memory_maintenance_job.py", "memory_layers.py",
    ):
        path = APP / name
        source = path.read_text()
        source = source.replace("public_settings", "review_ready").replace("review_ready()[\"glm_enabled\"]", "review_ready()")
        files[path] = source

    for path, source in files.items():
        compile(source, str(path), "exec")
    return files


if __name__ == "__main__":
    release.patches = patches
    release.BACKUP = APP.parent / "model-role-routing-backup"
    release.main()
