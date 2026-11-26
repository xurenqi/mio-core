"""Only new persistence/lifecycle integration tests; no compression engine replay."""
import tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
import context_store as s
class StoreIntegration(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();s.ROOT=Path(self.tmp.name)
 def tearDown(self):self.tmp.cleanup()
 def test_full_raw_survives_clear_but_not_active_context(self):
  text='x'*1800+' keep-code-7315'
  s.append('owner-a','session-a','request-a',text,None)
  self.assertEqual(s.load('owner-a','session-a')[2],[])
  s.append('owner-a','session-a','request-a',text,'full reply'*80)
  self.assertEqual(s.load('owner-a','session-a')[2][0]['content'],text)
  self.assertEqual(s.load('owner-b','session-a')[2],[])
  s.clear('owner-a','session-a','clear-key')
  self.assertEqual(s.load('owner-a','session-a')[2],[])
  with s.connect() as d:self.assertEqual(d.execute('SELECT user FROM turns').fetchone()[0],text)
  s.clear('owner-a','session-a','clear-key')
  self.assertEqual(s.load('owner-a','session-a')[0]['generation'],1)
 def test_summary_sources_cas_and_clear_isolation(self):
  for i in range(3):s.append('a','c',str(i),'user'+str(i),'answer'+str(i))
  snap,parent,rows=s.load('a','c')
  r=SimpleNamespace(covered_ids=tuple(x['id'] for x in rows[:4]),summary='source-backed summary')
  digest=s.commit('a','c',snap,parent,r,rows)
  _,saved,remaining=s.load('a','c');self.assertEqual(saved['source_sha'],digest);self.assertEqual(remaining,rows[4:])
  s.clear('a','c','clear-1')
  with self.assertRaises(PermissionError):s.commit('a','c',snap,parent,r,rows)
  self.assertIsNone(s.load('a','c')[1])
  with s.connect() as d:self.assertEqual(d.execute('SELECT count(*) FROM turns').fetchone()[0],3)
if __name__=='__main__':unittest.main()
