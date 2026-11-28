from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import json,hashlib
import context_store,model_roles,l4_preview_plan as planner
from maintenance_lookup import get
from l4_evidence import inherited,entries
with TemporaryDirectory(prefix='l32-roles-test-') as tmp:
 context_store.ROOT=Path(tmp)
 owner='synthetic-role-owner';docs={}
 for i,word in [(1,'甲741'),(2,'乙852')]:
  user=('虚构蓝松'+word+'当时待验收。')*8
  context_store.append(owner,'storage_20261127_evening','raw-'+str(i),user,'确认。',created=1760000000+i*60)
  raw={'conversation':'storage_20261127_evening','generation':0,'turn_id':i,'user':user,'assistant':'确认。'}
  docs['auto-'+str(i)*32+'.md']='# 自动转存对话（原文资料）\n\n'+json.dumps(raw,ensure_ascii=False,indent=2)+'\n'
 docs=dict(reversed(list(docs.items())))
 with closing(context_store.readonly()) as db:before=[tuple(r) for r in db.execute('SELECT * FROM turns')]
 bad={'id':'bad','text':'# 自动转存对话（原文资料）\n\n'+json.dumps({**raw,'generation':99},ensure_ascii=False)}
 try:inherited(owner,[bad])
 except ValueError as e:assert str(e)=='unverified_l32_raw_source'
 else:raise AssertionError('tampered source accepted')
 def mock(owner,messages,tools):
  body=json.loads(messages[1]['content']);out=[]
  assert 'now_utc' not in body
  for row in body['documents']:
   assert 'last_used' not in row and 'l4_inherited' not in row
   assert 'storage_20261127_evening' not in row['text'] and 'turn_id' not in row['text']
   original=json.loads(row['text'])['historical_dialogue']
   assert set(original)=={'user','assistant'} and original['assistant']=='确认。'
   word='甲741' if '甲741' in original['user'] else '乙852'
   out.append({'text':'历史对话中用户提出蓝松'+word+'当时待验收，月汐回复确认。','sources':[row['id']]})
  return {'action':'compact','entries':out}
 model_roles.compression_l4=mock
 c=get({},docs,'',([],None),None,7)
 out=planner.plan(docs,owner=owner,l4_context=c)
 assert out['state']=='proposed',out
 for word,tid in [('甲741',1),('乙852',2)]:
  lines=[line for line in out['content'].splitlines() if word in line]
  assert len(lines)==1 and '#'+str(tid)+'（记录时间' in lines[0],lines
 with closing(context_store.readonly()) as db:assert before==[tuple(r) for r in db.execute('SELECT * FROM turns')]
 for value in ['2099年1月1日','1月1日','2099-01-01']:
  try:entries([{'text':'发生于'+value,'sources':['s1']}],[{'id':'s1','text':'无日期'}],{})
  except ValueError as e:assert str(e)=='unverified_l4_timestamp'
  else:raise AssertionError(value)
 print('PASS reversed source order, exact role projection, per-fact original source/time inheritance, tampered source and Chinese/ISO date rejection, archive unchanged')
