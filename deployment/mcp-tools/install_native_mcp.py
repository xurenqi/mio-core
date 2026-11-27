"""Prepare a dynamic MCP patch for the deployed bridge and its existing core planner."""

from pathlib import Path

from install_auto_memory import APP, once

HERE = Path(__file__).resolve().parent


def patches():
    worker = (APP / "reme_execution.py").read_text()
    marker = "  if state['kind']=='model':\n"
    worker = once(worker, marker, """  if state['kind']=='external_tool':
   from signed_mcp import complete_external
   complete_external(q,owner,jid,attempt,permit,owner_root(owner),state,bounded);return
""" + marker)
    marker = "   payload=json.dumps(bounded({'messages':state['messages'],'scope':r['scope']}),ensure_ascii=False,separators=(',',':'))"
    worker = once(worker, marker, """   from signed_mcp import model_payload
   model_input=model_payload(owner_root(owner),state,r['scope'],permit['expires'])
   with q.tx():
    current=q.job(owner,jid)
    if current['state']!='running' or current['attempt']!=attempt:return
    q.auth(owner,current['scope'],current['epoch'])
    if time.time()>=permit['expires']:raise Denied('expired before model')
    q.save_data(jid,state)
   payload=json.dumps(bounded(model_input),ensure_ascii=False,separators=(',',':'))""")
    marker = "state=q.data(jid);updated=model_result(result,state,r['scope'])"
    worker = once(worker, marker, """from signed_mcp import model_result_or_legacy
  state=q.data(jid);updated=model_result_or_legacy(result,state,r['scope'],model_result)""")

    planner = (APP / "reme_planner.py").read_text()
    marker = "set(data)!= {'messages','scope'}"
    planner = once(planner, marker, "set(data) not in ({'messages','scope'},{'messages','scope','mcp_tools'})")
    marker = "    result=send(request);choice=result['choices'][0]"
    planner = once(planner, marker, """    if 'mcp_tools' in data and request.get('tools'):
        from mcp_planning import discovered_schemas
        tools = discovered_schemas(data, TOOLS, READ)
        request['tools'] = tools
        if not tools:
            request.pop('tool_choice',None)
            request.pop('parallel_tool_calls',None)
""" + marker)

    files = {
        APP / "reme_execution.py": worker,
        APP / "reme_planner.py": planner,
        **{APP / name: (HERE / name).read_text() for name in (
            "signed_mcp.py", "native_mcp.py", "mcp_worker.py", "mcp_planning.py",
        )},
    }
    for path, source in files.items():
        compile(source, str(path), "exec")
    return files


if __name__ == "__main__":
    import install_memory_maintenance as release

    release.patches = patches
    release.BACKUP = APP.parent / "native-mcp-backup"
    release.main()
