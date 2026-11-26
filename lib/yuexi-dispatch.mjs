import {exact, hex, uuid, sha, sign, verify} from './control-protocol.mjs';

export const AUTH_PATH = '/api/yuexi/dispatch';
export const SYNTHETIC_CONVERSATION = 'memory_v2_synthetic_20261126';
const domain = 'mio-yuexi-fresh-v1\n';
const replyDomain = 'mio-yuexi-fresh-reply-v1\n';

// Only the existing trusted forwarder registers an envelope. No model input
// can supply the principal, request hash, grant revision or decision.
export async function registerYuexiDispatch(db, owner, requestKey, raw, nonce, now) {
  await db.prepare('DELETE FROM yuexi_dispatch WHERE expires < ?').bind(now-60).run();
  const row = await db.prepare(`INSERT INTO yuexi_dispatch
    (nonce,owner,request_key,envelope_sha256,grant_revision,expires)
    SELECT ?,?,?,?,revision,? FROM yuexi_grants
    WHERE owner=? AND enabled=1 AND (limited=0 OR expires>?) RETURNING nonce`)
    .bind(nonce,owner,requestKey,await sha(raw),now+30,owner,now).first();
  return Boolean(row);
}

export async function freshYuexiDecision({db,secret,raw,signature,now=Math.floor(Date.now()/1000)}) {
  if (typeof raw !== 'string' || new TextEncoder().encode(raw).length>1024 ||
      !await verify(secret,domain+raw,signature)) throw Error('unauthorized');
  const b=JSON.parse(raw);
  exact(b,['owner','request_key','envelope_sha256','nonce','challenge','phase','timestamp']);
  if (!hex.test(b.owner) || !hex.test(b.envelope_sha256) || !uuid.test(b.nonce) ||
      !uuid.test(b.challenge) || !/^[A-Za-z0-9_-]{8,80}$/.test(b.request_key) ||
      !['context','dispatch'].includes(b.phase) || !Number.isInteger(b.timestamp) ||
      Math.abs(now-b.timestamp)>5) throw Error('unauthorized');
  const predicate=`nonce=? AND owner=? AND request_key=? AND envelope_sha256=?
    AND expires>? AND consumed=0 AND EXISTS (SELECT 1 FROM yuexi_grants g
    WHERE g.owner=yuexi_dispatch.owner AND g.revision=yuexi_dispatch.grant_revision
    AND g.enabled=1 AND (g.limited=0 OR g.expires>?))`;
  // Consume exactly once at dispatch, including across concurrent callbacks.
  const query=b.phase==='dispatch'
    ? `UPDATE yuexi_dispatch SET consumed=1 WHERE ${predicate} RETURNING nonce`
    : `SELECT nonce FROM yuexi_dispatch WHERE ${predicate}`;
  const row=await db.prepare(query).bind(b.nonce,b.owner,b.request_key,b.envelope_sha256,now,now).first();
  const body=JSON.stringify({allowed:Boolean(row),challenge:b.challenge,phase:b.phase});
  return {body,signature:await sign(secret,replyDomain+body)};
}
