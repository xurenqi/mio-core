"""Record model-phase diagnostics without retaining prompts or provider errors."""


from install_auto_memory import APP, once
import install_memory_maintenance as release


def patches():
    path = APP / "reme_execution.py"
    source = path.read_text()
    source = once(source, " q=Tasks(path)\n try:\n", """ q=Tasks(path)
 model_phase=None
 model_finish=None
 model_started=None
 try:
""")
    source = once(source, "   from signed_mcp import model_payload\n", """   model_phase='prepare'
   model_started=time.monotonic()
   from signed_mcp import model_payload
""")
    source = once(source, "   from model_roles import plan as configured_plan\n", """   model_phase='provider'
   from model_roles import plan as configured_plan
""")
    source = once(source, "   complete_model(q,owner,jid,attempt,result)\n", """   model_phase='validate'
   finish=result.get('finish_reason') if isinstance(result,dict) else None
   model_finish=finish if finish in ('stop','tool_calls','length','content_filter','interrupted') else 'unknown'
   complete_model(q,owner,jid,attempt,result)
""")
    source = once(source, "    data=q.data(jid);data['error']=type(error).__name__;q.save_data(jid,data)\n", """    data=q.data(jid);data['error']=type(error).__name__
    if model_phase is not None:
     data['model_failure']={'phase':model_phase,'finish':model_finish,
                            'elapsed_ms':round((time.monotonic()-model_started)*1000)}
    q.save_data(jid,data)
""")
    report = APP / "reme_runtime.py"
    runtime = once(report.read_text(), "error=data.get('error'),effects=", "error=data.get('error'),model_failure=data.get('model_failure'),effects=")
    return {path: source, report: runtime}


if __name__ == "__main__":
    release.patches = patches
    release.BACKUP = APP.parent / "cognition-telemetry-backup"
    release.main()
