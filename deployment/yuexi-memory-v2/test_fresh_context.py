import hashlib
import hmac
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

from fresh_context import ContextCaller, FreshAuthorization, URL
from memory_core.facts_v2 import FactStore
from memory_core.context_v2 import ContextStore
from memory_core.hybrid_v2 import DIM
from memory_core.reader_v2 import MemoryReader


class Embedder:
    model_id = 'synthetic-only'
    def embed(self, texts, *, query):
        return [[1.]+[0.]*(DIM-1) for _ in texts]


class CallbackTransport:
    """Wire-format fixture, never evidence of live Sites authorization."""
    allowed = True
    corrupt = False
    calls = 0
    def open(self, req, timeout):
        self.calls += 1
        expected = hmac.new(b'synthetic-shared-value', b'mio-yuexi-fresh-v1\n'+req.data, hashlib.sha256).hexdigest()
        assert req.get_header('X-mio-yuexi-fresh') == expected
        b=json.loads(req.data)
        body=json.dumps(dict(allowed=self.allowed,phase=b['phase'],challenge=b['challenge'])).encode()
        sig=hmac.new(b'synthetic-shared-value', b'mio-yuexi-fresh-reply-v1\n'+body,hashlib.sha256).hexdigest()
        response=io.BytesIO(body)
        response.status=200
        response.headers={'x-mio-yuexi-fresh-reply':'bad' if self.corrupt else sig}
        response.geturl=lambda:URL
        return response


class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'synthetic.db';self.embedder=Embedder()
        with FactStore(self.path) as store:
            for owner,code in [('yuexi','琥珀5639'),('mio','玄铁8241')]:
                text='虚构项目霜桥的代号是'+code
                store.put(owner,'private','code',expected_revision=0,entity='霜桥',content=text,
                    source_locator='synthetic:'+owner,source_text=text,quote=text,quote_start=0)
        with ContextStore(self.path,self.embedder) as store:
            store.rebuild('yuexi','private');store.rebuild('mio','private')
        self.reader=MemoryReader(self.path,self.embedder,'yuexi','private')
        self.raw=json.dumps(dict(owner='a'*64,request=dict(operation='chat',request_key='synthetic-request',
            message='霜桥的代号是什么？'))).encode()
        self.transport=CallbackTransport();self.calls=[]
        self.auth=FreshAuthorization(raw=self.raw,nonce='9b027270-355c-4356-8a16-2ff75689828c',
            secret='synthetic-shared-value',site_bearer='synthetic-platform-value',opener=self.transport)

    def caller(self, method, params, *args):
        self.calls.append(params)
        return {'content':[{'type':'text','text':'synthetic-generation-receipt'}]}

    def wrapper(self):
        return ContextCaller(caller=self.caller,authorization=self.auth,reader=self.reader,enabled=True,raw=self.raw)

    def dispatch(self, wrapper):
        return wrapper('tools/call',{'name':'yuexi_analyze','arguments':{'prompt':'原有对话\n霜桥的代号是什么？'}})

    def test_automatic_real_reader_with_signed_callback_format(self):
        before=hashlib.sha256(self.path.read_bytes()).hexdigest()
        w=self.wrapper();self.dispatch(w)
        self.assertEqual(w.memory_status,'included');self.assertEqual(self.transport.calls,3)
        prompt=self.calls[0]['arguments']['prompt']
        self.assertIn('琥珀5639',prompt);self.assertNotIn('玄铁8241',prompt)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(),before)

    def test_bad_signature_or_denied_never_generates(self):
        for corrupt in (False,True):
            self.transport.allowed=False;self.transport.corrupt=corrupt
            with self.assertRaises(PermissionError):self.dispatch(self.wrapper())
        self.assertEqual(self.calls,[])

    def test_revocation_at_dispatch_never_generates(self):
        original=self.auth.check
        def check(owner,phase='context'):
            if phase=='dispatch':self.transport.allowed=False
            return original(owner,phase)
        self.auth.check=check
        w=self.wrapper()
        with self.assertRaises(PermissionError):self.dispatch(w)
        self.assertEqual(w.memory_status,'authorization_denied');self.assertEqual(self.calls,[])

    def test_disabled_preserves_original_call_without_memory(self):
        w=ContextCaller(caller=self.caller)
        self.dispatch(w);self.assertEqual(w.memory_status,'disabled')
        self.assertEqual(self.transport.calls,0)
        self.assertEqual(self.calls[0]['arguments']['prompt'],'原有对话\n霜桥的代号是什么？')

    def test_transport_failure_fails_closed(self):
        def fail(*args,**kwargs):raise OSError('synthetic network failure')
        self.transport.open=fail
        with self.assertRaises(PermissionError):self.dispatch(self.wrapper())
        self.assertEqual(self.calls,[])


if __name__=='__main__':unittest.main()
