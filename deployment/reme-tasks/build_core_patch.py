"""Retain original API/authentication; add a bounded planning-only branch."""
import ast,copy,hashlib
from pathlib import Path

ROOT=Path(__file__).resolve().parent
source=Path('/home/ubuntu/.local/share/yuexi-core-settings/server.py').read_bytes()
assert hashlib.sha256(source).hexdigest()=='b05be316f0f26283f5c78d60932db69c005f9813b88a6e5c77bd6334e3c65a34'
s=source.decode();tree=ast.parse(s)
api=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='api')
cloned=copy.deepcopy(api);cloned.name='_reme_task_api'
timeouts=[n for n in ast.walk(cloned) if isinstance(n,ast.keyword) and n.arg=='timeout']
assert len(timeouts)==1 and timeouts[0].value.value==25
timeouts[0].value=ast.Constant(value=8)
invoke=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='invoke')
branch=next(n for n in invoke.body if isinstance(n,ast.If) and ast.unparse(n.test)=="name == 'yuexi_analyze'")
call=next(n for n in ast.walk(branch) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='api')
assert len(call.args)==4 and isinstance(call.args[3],ast.Dict)
call=copy.deepcopy(call);call.func=ast.Name(id='_reme_task_api',ctx=ast.Load());call.args[3]=ast.Name(id='payload',ctx=ast.Load())
expression=ast.unparse(call)
hook=["if args['prompt'].startswith('[REME_TASK_PLAN_V1]\\n'):\n",
 '    from pathlib import Path as _TaskPath\n',
 "    if _TaskPath('/opt/mio-yuexi/reme/enabled').read_text().strip()!='synthetic': raise ValueError('task planner disabled')\n",
 '    import sys as _task_sys\n',
 "    if '/opt/mio-yuexi/reme' not in _task_sys.path: _task_sys.path.insert(0,'/opt/mio-yuexi/reme')\n",
 '    from reme_planner import plan as _task_plan\n',
 f"    return _task_plan(lambda payload: {expression}, os.environ['DEEPSEEK_MODEL'], args['prompt'][len('[REME_TASK_PLAN_V1]\\n'):])\n"]
lines=s.splitlines(keepends=True);offset=branch.body[0].lineno-1
lines[offset:offset]=[' '*(branch.col_offset+4)+h for h in hook]
lines[api.end_lineno:api.end_lineno]=['\n\n'+ast.unparse(cloned)+'\n']
candidate=''.join(lines);compile(candidate,'candidate-core.py','exec')
after=ast.parse(candidate)
old={n.name:ast.dump(n,include_attributes=False) for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
new={n.name:ast.dump(n,include_attributes=False) for n in after.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
assert all(old[n]==new[n] for n in old if n!='invoke')
assert set(new)-set(old)=={'_reme_task_api'}
(ROOT/'candidate-core.py').write_text(candidate)
print('planning-only candidate compiled; original API and authentication class unchanged')
