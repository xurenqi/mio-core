"""Trusted-host caller wrapper. Never call before agent.handle admission.

No listener, grant, write API, extractor, or production-memory path is added.
Service wiring must supply the signed envelope's existing nonce and credentials
from its protected runtime, never from chat arguments.
"""
import hashlib
import hmac
import json
import time
import urllib.request
import uuid

URL = 'https://mio-core-control.xuren-qib.chatgpt.site/api/yuexi/dispatch'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class FreshAuthorization:
    def __init__(self, *, raw, nonce, secret, site_bearer, opener=None, clock=time.time):
        envelope = json.loads(raw)
        self.owner = envelope['owner']
        self.request_key = envelope['request']['request_key']
        self.digest = hashlib.sha256(raw).hexdigest()
        self.nonce, self.secret, self.site_bearer = nonce, secret, site_bearer
        self.clock = clock
        self.opener = opener or urllib.request.build_opener(
            urllib.request.ProxyHandler({}), NoRedirect())

    def check(self, owner, phase='context'):
        if owner != self.owner or phase not in ('context', 'dispatch'):
            return False
        body = json.dumps(dict(owner=owner, request_key=self.request_key,
            envelope_sha256=self.digest, nonce=self.nonce,
            challenge=str(uuid.uuid4()), phase=phase,
            timestamp=int(self.clock())), separators=(',', ':')).encode()
        stamp = hmac.new(self.secret.encode(), b'mio-yuexi-fresh-v1\n'+body,
                         hashlib.sha256).hexdigest()
        req = urllib.request.Request(URL, data=body, method='POST', headers={
            'Content-Type': 'application/json', 'x-mio-yuexi-fresh': stamp,
            'OAI-Sites-Authorization': 'Bearer '+self.site_bearer})
        started = self.clock()
        try:
            with self.opener.open(req, timeout=2) as response:
                if response.status != 200 or response.geturl() != URL:
                    return False
                raw = response.read(1025)
                signature = response.headers.get('x-mio-yuexi-fresh-reply', '')
            if len(raw)>1024 or not 0 <= self.clock()-started <= 2:
                return False
            expected = hmac.new(self.secret.encode(), b'mio-yuexi-fresh-reply-v1\n'+raw,
                                hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                return False
            reply = json.loads(raw)
            request = json.loads(body)
            return (set(reply)=={'allowed','challenge','phase'} and
                    reply['allowed'] is True and reply['phase']==phase and
                    reply['challenge']==request['challenge'])
        except Exception:
            return False


class ContextCaller:
    """Wrap the existing caller; constructed per signed service request.

    Existing agent.handle still verifies, admits, deduplicates and builds
    dialogue. It calls this wrapper only for a new generation, so a replay
    never consumes a second dispatch decision or invokes the model again.
    """
    def __init__(self, *, caller, authorization=None, reader=None, enabled=False,
                 raw=None, bridge_factory=None):
        self.caller, self.authorization = caller, authorization
        self.memory_status = 'disabled'
        self.enabled = enabled
        if not enabled:
            return
        if authorization is None or raw is None:
            raise ValueError('fresh authorization and signed envelope required')
        if bridge_factory is None:
            from memory_core.yuexi_context_v2 import YuexiContextBridge
            bridge_factory = YuexiContextBridge
        self.envelope = json.loads(raw)
        if self.envelope['owner'] != authorization.owner:
            raise PermissionError('identity mismatch')
        self.bridge = bridge_factory(authenticated_owner=authorization.owner,
            reader=reader, enabled=True, authorize=authorization.check)
        self.memory_status = 'not_run'

    def __call__(self, method, params, *args, **kwargs):
        if not self.enabled or method != 'tools/call':
            return self.caller(method, params, *args, **kwargs)
        request = self.envelope['request']
        if (request['operation'] != 'chat' or params.get('name') != 'yuexi_analyze'
                or set(params.get('arguments', {})) != {'prompt'}):
            raise PermissionError('unexpected generation dispatch')
        prepared = self.bridge.prepare(owner=self.authorization.owner,
            message=request['message'], existing_prompt=params['arguments']['prompt'])
        self.memory_status = prepared.memory_status
        # Last host operation before entering the original generation caller.
        # A failed callback never falls back to unauthorised normal generation.
        if not self.authorization.check(self.authorization.owner, 'dispatch'):
            self.memory_status = 'authorization_denied'
            raise PermissionError('dispatch authorization denied')
        return self.caller(method, dict(params, arguments={'prompt':prepared.prompt}),
                           *args, **kwargs)
