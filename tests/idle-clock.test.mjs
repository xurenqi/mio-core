import {test} from 'node:test';
import assert from 'node:assert/strict';
import {idleClockRequest} from '../lib/idle-cognition-runner.mjs';
import {sign} from '../lib/control-protocol.mjs';
test('heartbeat authenticates only bounded fresh transport requests',async()=>{
  const secret='synthetic-idle-clock-issuer-00000000000';
  const body={protocol:'yuexi-idle-clock-v1',timestamp:1000,nonce:crypto.randomUUID()};
  const send=async(b,now=1000)=>{
    const raw=JSON.stringify(b);
    return idleClockRequest(secret,raw,await sign(secret,'mio-yuexi-idle-clock-v1\n'+raw),now);
  };
  assert.equal(JSON.parse((await send(body)).reply).accepted,true);
  assert.equal(await send(body,1006),null);
  assert.equal(await send({...body,owner:'cannot-choose-owner'}),null);
  assert.equal(await idleClockRequest(secret,JSON.stringify(body),'0'.repeat(64),1000),null);
});
