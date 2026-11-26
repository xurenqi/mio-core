"""Same conservative current-message gate used by the trusted Sites host."""
import json,re
from pathlib import Path
RULES=json.loads(Path(__file__).with_name('write_intent_rules.json').read_text())
def explicit_memory_write(message):
 if not isinstance(message,str):return False
 clean=re.sub(RULES['strip_quotes'],'',message.strip(),flags=re.S)
 return not any(re.search(p,clean,re.I|re.S) for p in RULES['deny']) and any(re.search(p,clean,re.I|re.S) for p in RULES['allow'])
