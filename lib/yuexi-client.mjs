import {normalizeYuexiArguments} from "./yuexi-protocol.mjs";
import {sign, verify} from "./control-protocol.mjs";
import {registerYuexiDispatch,SYNTHETIC_CONVERSATION} from './yuexi-dispatch.mjs';
import {callYuexiTwoPhase} from './yuexi-two-phase.mjs';

export const validGrantMinutes = n => Number.isSafeInteger(n) && n >= 0 && n <= 52560000;
export const YUEXI_DURATIONS = [0, 60, 240, 480, 1440, 10080, 43200];
const endpoint = "https://control.clemio.top/yuexi";
const replyPattern = /^[a-f0-9]{64}$/;

export function parseYuexiGrantForm(body) {
  const form = new URLSearchParams(body);
  const keys = [...form.keys()];
  if (keys.some(k => !["action", "limited", "minutes"].includes(k)) ||
      new Set(keys).size !== keys.length) throw Error("invalid_grant_form");
  const action = form.get("action");
  if (action === "revoke" && keys.length === 1) return {action};
  if (!["authorize", "save"].includes(action) ||
      !["on", null].includes(form.get("limited"))) throw Error("invalid_grant_form");
  const raw = form.get("minutes");
  if (!raw || !/^\d+$/.test(raw) || !validGrantMinutes(Number(raw))) throw Error("invalid_grant_form");
  return {action, limited:form.has("limited"), minutes:Number(raw)};
}

export function yuexiGrantActive(grant, now) {
  return Boolean(grant && grant.enabled === 1 &&
    (grant.limited === 0 || grant.expires > Math.floor(now)));
}

export async function getYuexiGrant(db, owner) {
  return await db.prepare("SELECT expires, limited, minutes, enabled, preference_limited FROM yuexi_grants WHERE owner=?")
    .bind(owner).first() ?? {expires:0, limited:0, minutes:480, enabled:0, preference_limited:0};
}

export async function setYuexiGrant(db, owner, input, now) {
  if (input.action === "revoke") {
    await db.prepare("UPDATE yuexi_grants SET enabled=0, expires=0, revision=revision+1 WHERE owner=?").bind(owner).run();
    return;
  }
  if (!["save", "authorize"].includes(input.action) || typeof input.limited !== "boolean" ||
      !validGrantMinutes(input.minutes)) throw Error("invalid_grant_form");
  const limited = input.limited ? 1 : 0;
  // Saving preferences never changes an existing grant. Zero always revokes.
  const enabled = input.action === "authorize" && input.minutes !== 0 ? 1 : 0;
  const expires = enabled && limited ? Math.floor(now) + input.minutes * 60 : 0;
  if (input.action === "save" && input.minutes !== 0) {
    await db.prepare(`INSERT INTO yuexi_grants (owner,expires,limited,minutes,enabled,preference_limited)
      VALUES (?,0,?,?,0,?) ON CONFLICT(owner) DO UPDATE SET minutes=excluded.minutes,
      preference_limited=excluded.limited`).bind(owner,limited,input.minutes,limited).run();
    return;
  }
  await db.prepare(`INSERT INTO yuexi_grants (owner,expires,limited,minutes,enabled,preference_limited) VALUES (?,?,?,?,?,?)
    ON CONFLICT(owner) DO UPDATE SET expires=excluded.expires,limited=excluded.limited,
    minutes=excluded.minutes,enabled=excluded.enabled,preference_limited=excluded.preference_limited,revision=yuexi_grants.revision+1`)
    .bind(owner,expires,limited,input.minutes,enabled,limited).run();
}

export async function callYuexi({db, owner, secret, tool, args, freshAuthorization=false, twoPhase=false, fetcher=fetch, now=Date.now() / 1000}) {
  const normalized = normalizeYuexiArguments(tool, args);
  if(twoPhase&&normalized.operation==='chat'&&normalized.conversation_id===SYNTHETIC_CONVERSATION)
    return callYuexiTwoPhase({db,owner,secret,request:normalized,fetcher});
  const seconds = Math.floor(now);
  let grant;
  try {
    grant = await getYuexiGrant(db, owner);
  } catch {
    throw new Error("yuexi_grant_storage");
  }
  if (!yuexiGrantActive(grant, seconds)) return {state:"authorization_required", answer:null};
  const body = JSON.stringify({owner, request: normalized, timestamp: seconds});
  let signature;
  try {signature = await sign(secret,"mio-yuexi-task-v1\n"+body);}
  catch {throw new Error("yuexi_signing_failed");}
  const nonce = crypto.randomUUID();
  if (freshAuthorization && normalized.operation==='chat' && normalized.conversation_id===SYNTHETIC_CONVERSATION &&
      !await registerYuexiDispatch(db,owner,normalized.request_key,body,nonce,seconds))
    return {state:'authorization_required',answer:null};
  let response;
  try { response = await fetcher(endpoint, {
    method:"POST", redirect:"manual", signal:AbortSignal.timeout(18000), body,
    headers:{"content-type":"application/json", "x-mio-yuexi-signature":signature, "x-mio-yuexi-nonce":nonce}
  }); } catch (error) {
    if (error?.name === "TimeoutError" || error?.name === "AbortError") throw error;
    throw new Error("yuexi_fetch_failed");
  }
  if (!response.ok) throw new Error("yuexi_upstream_http_" + response.status);
  const expectedHeader = response.headers.get("x-mio-yuexi-response");
  if (!replyPattern.test(expectedHeader ?? "")) throw new Error("yuexi_invalid_response");
  const reader = response.body?.getReader();
  if (!reader) throw new Error("yuexi_invalid_response");
  const chunks = [];
  let length = 0;
  while (true) {
    const part = await reader.read();
    if (part.done) break;
    length += part.value.length;
    if (length > 16000) {
      await reader.cancel();
      throw new Error("yuexi_invalid_response");
    }
    chunks.push(part.value);
  }
  const bytes = new Uint8Array(length);
  let offset = 0;
  for (const chunk of chunks) {bytes.set(chunk,offset); offset += chunk.length;}
  const raw = new TextDecoder("utf-8",{fatal:true}).decode(bytes);
  if (!await verify(secret,"mio-yuexi-reply-v1\n"+nonce+"\n"+raw,expectedHeader)) throw new Error("yuexi_invalid_response");
  const result = JSON.parse(raw);
  if (!result || !["done","failed","cleared","uncertain","running","rate_limit","daily_limit",
    "request_key_conflict","conversation_busy"].includes(result.state) ||
    !(result.answer === null || typeof result.answer === "string")) throw new Error("yuexi_invalid_response");
  const statuses=['disabled','not_run','included','empty','unavailable','no_budget','authorization_denied'];
  if (result.memory_status!==undefined && !statuses.includes(result.memory_status))
    throw new Error('yuexi_invalid_response');
  return {state:result.state,answer:result.answer,
    ...(result.memory_status!==undefined?{memory_status:result.memory_status}:{})};
}



