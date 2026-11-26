from dataclasses import replace, asdict
import hashlib
import hmac
import json
from pathlib import Path
import tempfile
import time
import unittest

from pilot_v2_handler import process
from memory_core.facts_v2 import FactStore
from memory_core.context_v2 import ContextStore
from memory_core.reader_v2 import MemoryReader
from memory_core.e5_v2 import E5Embedder
from memory_core.yuexi_dispatch_v2 import Binding, PILOT_CONVERSATION

VALUE='synthetic-test-value-only'
ASSETS=Path('/home/ubuntu/yuexi-embedding-pilot.tCM0C7')


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.embed=E5Embedder(ASSETS/'model.onnx',ASSETS/'tokenizer.json',
            expected_tokenizer_sha256='0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39')

    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.path=self.root/'synthetic.db';self.now=int(time.time());self.calls=0
        with FactStore(self.path) as s:
            for owner,code in [('yuexi','青瓷9064'),('mio','赤铜3187')]:
                text='虚构项目霜桥的代号是'+code
                s.put(owner,'private','code',expected_revision=0,entity='霜桥',content=text,
                    source_locator='synthetic:'+owner,source_text=text,quote=text,quote_start=0)
        with ContextStore(self.path,self.embed) as s:
            s.rebuild('yuexi','private');s.rebuild('mio','private')
        self.reader=MemoryReader(self.path,self.embed,'yuexi','private')
        self.original=json.dumps(dict(owner='a'*64,request=dict(operation='chat',request_key='synthetic-request',
            conversation_id=PILOT_CONVERSATION,message='霜桥的代号是什么？')),ensure_ascii=False)
        self.binding=Binding('a'*64,'synthetic-request',PILOT_CONVERSATION,
            hashlib.sha256(self.original.encode()).hexdigest(),'nonce-synthetic',1)

    def caller(self,method,params,*args):
        self.calls+=1
        self.assertEqual(method,'tools/call')
        self.assertIn('青瓷9064',params['arguments']['prompt'])
        self.assertNotIn('赤铜3187',params['arguments']['prompt'])
        return dict(content=[dict(type='text',text='青瓷9064')])

    def invoke(self,phase,*,b=None,wrong=False,wire_value=VALUE,**extra):
        raw=json.dumps(dict(protocol='yuexi-memory-v2',phase=phase,timestamp=self.now,
            binding=asdict(b or self.binding),**extra),ensure_ascii=False,separators=(',',':')).encode()
        signature=hmac.new(VALUE.encode(),('mio-yuexi-'+phase+'-v2\n').encode()+raw,hashlib.sha256).hexdigest()
        return process(raw,'0'*64 if wrong else signature,wire_value,self.root/'tasks.db','synthetic-core-value',
            now=self.now,caller=self.caller,state_dir=self.root/'pilot',memory_reader=self.reader)

    def prepare(self,**kwargs):
        return self.invoke('prepare',original=self.original,expires=self.now+20,**kwargs)

    def commit(self,p,**kw):
        return self.invoke('commit',preparation_id=p['preparation_id'],digest=p['digest'],
            expires=p['expires'],permit_expires=self.now+5,**kw)

    def test_real_e5_two_phases_and_durable_replay(self):
        before=hashlib.sha256(self.path.read_bytes()).hexdigest()
        p=self.prepare();self.assertEqual(self.calls,0);self.assertEqual(p['memory_status'],'included')
        self.assertNotIn('青瓷',json.dumps(p,ensure_ascii=False))
        self.assertEqual(self.prepare()['preparation_id'],p['preparation_id'])
        r=self.commit(p);self.assertEqual(r['answer'],'青瓷9064');self.assertEqual(self.calls,1)
        self.assertEqual(self.commit(p)['answer'],'青瓷9064');self.assertEqual(self.calls,1)
        self.assertEqual(self.invoke('receipt')['memory_status'],'included')
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(),before)

    def test_bad_signature_identity_revision_digest_and_expiry(self):
        with self.assertRaises(PermissionError):self.prepare(wrong=True)
        p=self.prepare()
        for b in [replace(self.binding,owner='b'*64),replace(self.binding,grant_revision=2),
                  replace(self.binding,body_sha256='c'*64),replace(self.binding,nonce='other-nonce')]:
            with self.assertRaises(PermissionError):self.commit(p,b=b)
        with self.assertRaises(PermissionError):self.commit(dict(p,digest='d'*64))
        self.now=p['expires']
        with self.assertRaises(PermissionError):self.commit(p)
        self.assertEqual(self.calls,0)

    def test_generation_failure_is_uncertain_and_cannot_repeat(self):
        p=self.prepare()
        def fail(*a):self.calls+=1;raise TimeoutError('synthetic failure')
        self.caller=fail
        r=self.commit(p);self.assertEqual(r['state'],'uncertain')
        self.assertEqual(self.commit(p)['state'],'uncertain');self.assertEqual(self.calls,1)

    def test_stale_index_fallback(self):
        with FactStore(self.path) as s:
            text='虚构霜桥代号更新'
            s.put('yuexi','private','code',expected_revision=1,entity='霜桥',content=text,
                source_locator='synthetic:new',source_text=text,quote=text,quote_start=0)
        self.assertEqual(self.prepare()['memory_status'],'unavailable')
        self.assertEqual(self.calls,0)

    def test_empty_catalog_returns_empty_without_generation(self):
        path=self.root/'empty.db'
        with FactStore(path):pass
        with ContextStore(path,self.embed) as s:s.rebuild('yuexi','private')
        self.reader=MemoryReader(path,self.embed,'yuexi','private')
        self.assertEqual(self.prepare()['memory_status'],'empty')
        self.assertEqual(self.calls,0)

    def test_credential_echo_never_enters_receipt(self):
        p=self.prepare()
        self.caller=lambda *a:dict(content=[dict(type='text',text='synthetic-core-value')])
        r=self.commit(p)
        self.assertEqual(r['state'],'uncertain');self.assertIsNone(r['answer'])

    def test_existing_byte_key_representation(self):
        p=self.invoke('prepare',original=self.original,expires=self.now+20,wire_value=VALUE.encode())
        self.assertEqual(p['state'],'prepared');self.assertEqual(self.calls,0)


if __name__=='__main__':unittest.main()
