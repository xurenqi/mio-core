from pathlib import Path
import reme,yaml,guard
from reme.application import Application
c=yaml.safe_load((Path(reme.__file__).parent/'config/default.yaml').read_text())
base=['search','list','traverse']; jobs={k:c['jobs'][k] for k in base+['index_update_loop']}; names=base[:]
for op in ['fetch','history','create','update','trash','restore']:
 name='memory_'+op; names.append(name); props={'path':{'type':'string'}}; req=['path']
 if op not in ('fetch','history'): props['expected_revision']={'type':'string'}; req.append('expected_revision')
 if op in ('create','update'): props['content']={'type':'string'}; req.append('content')
 if op=='restore': props['version']={'type':'string'}; req.append('version')
 jobs[name]={'backend':'base','description':'Guarded memory '+op,'parameters':{'type':'object','properties':props,'required':req},'steps':[{'backend':'guard_pilot_step','operation':op}]}
components={k:v for k,v in c['components'].items() if k in {'file_graph','file_catalog','file_chunker','keyword_index','file_store','tokenizer'}}
Application(workspace_dir=str(Path('workspace').resolve()),enable_logo=False,log_to_console=False,log_to_file=False,environment={},service={'backend':'mcp','transport':'stdio','jobs':names,'tool_error_on_failure':True},jobs=jobs,components=components).run_app()
