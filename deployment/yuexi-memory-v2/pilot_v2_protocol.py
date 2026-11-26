"""Purpose-bound wire verifier for the existing private Yuexi route."""
from dataclasses import asdict
import hashlib
import hmac
import json
import re
import time

from memory_core.yuexi_dispatch_v2 import Binding, PILOT_CONVERSATION

PROTOCOL = 'yuexi-memory-v2'


def verified(raw, signature, secret, now):
    if not 1 <= len(raw) <= 8192:
        raise PermissionError('invalid envelope')
    envelope = json.loads(raw)
    if not isinstance(envelope, dict):
        raise PermissionError('invalid envelope')
    phase = envelope.get('phase')
    extra = {'prepare': {'original', 'expires'},
             'commit': {'preparation_id', 'digest', 'expires', 'permit_expires'},
             'receipt': set()}
    if phase not in extra or set(envelope) != {'protocol', 'phase', 'timestamp', 'binding'} | extra[phase]:
        raise PermissionError('invalid envelope')
    if envelope['protocol'] != PROTOCOL or type(envelope['timestamp']) is not int or abs(now-envelope['timestamp']) > 5:
        raise PermissionError('stale envelope')
    expected = hmac.new(secret.encode(), ('mio-yuexi-'+phase+'-v2\n').encode()+raw,
                        hashlib.sha256).hexdigest()
    if not isinstance(signature,str) or not hmac.compare_digest(signature, expected):
        raise PermissionError('invalid signature')
    b = Binding(**envelope['binding'])
    b.validate()
    if not re.fullmatch('[a-f0-9]{64}', b.owner) or not re.fullmatch('[A-Za-z0-9_-]{8,80}', b.request_key):
        raise PermissionError('invalid identity')
    if phase == 'prepare':
        original = envelope['original']
        if not isinstance(original,str) or hashlib.sha256(original.encode()).hexdigest() != b.body_sha256:
            raise PermissionError('original mismatch')
        original = json.loads(original)
        if set(original) != {'owner','request'} or original['owner'] != b.owner:
            raise PermissionError('owner mismatch')
        r = original['request']
        if r.get('operation') != 'chat' or r.get('request_key') != b.request_key or r.get('conversation_id') != PILOT_CONVERSATION:
            raise PermissionError('request mismatch')
        if type(envelope['expires']) is not int or not now < envelope['expires'] <= now+30:
            raise PermissionError('invalid deadline')
    if phase == 'commit':
        if (not isinstance(envelope['preparation_id'],str) or
            not re.fullmatch('[a-f0-9]{32}',envelope['preparation_id']) or
            not isinstance(envelope['digest'],str) or not re.fullmatch('[a-f0-9]{64}',envelope['digest']) or
            type(envelope['expires']) is not int or type(envelope['permit_expires']) is not int or
            not now < envelope['permit_expires'] <= min(now+5,envelope['expires'])):
            raise PermissionError('invalid commit')
    return phase, b, envelope


def receipt(phase, binding, row):
    return dict(protocol=PROTOCOL, phase=phase, binding=asdict(binding), **row)
