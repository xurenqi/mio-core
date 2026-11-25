import {normalizeYuexiArguments, signedPayload} from "./yuexi-protocol.mjs";
import {createHmac, randomUUID, timingSafeEqual} from "node:crypto";

const GRANT_SECONDS = 8 * 3600;
const endpoint = "https://control.clemio.top/yuexi";
const replyPattern = /^[a-f0-9]{64}$/;

export async function setYuexiGrant(db, owner, enabled, now) {
  if (enabled) {
    await db.prepare(`INSERT INTO yuexi_grants (owner,expires) VALUES (?,?)
      ON CONFLICT(owner) DO UPDATE SET expires=excluded.expires`).bind(owner, now + GRANT_SECONDS).run();
    return now + GRANT_SECONDS;
  }
  await db.prepare("DELETE FROM yuexi_grants WHERE owner=?").bind(owner).run();
  return null;
}

export async function callYuexi({db, owner, secret, tool, args, fetcher=fetch, now=Date.now() / 1000}) {
  const normalized = normalizeYuexiArguments(tool, args);
  const seconds = Math.floor(now);
  const grant = await db.prepare("SELECT expires FROM yuexi_grants WHERE owner=? AND expires>?")
    .bind(owner, seconds).first();
  if (!grant) return {state:"authorization_required", answer:null};
  const {body,signature} = signedPayload(secret, owner, normalized, seconds);
  const nonce = randomUUID();
  const response = await fetcher(endpoint, {
    method:"POST", redirect:"error", signal:AbortSignal.timeout(18000), body,
    headers:{"content-type":"application/json", "x-mio-yuexi-signature":signature, "x-mio-yuexi-nonce":nonce}
  });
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
    chunks.push(Buffer.from(part.value));
  }
  const raw = Buffer.concat(chunks);
  const expected = createHmac("sha256",secret).update("mio-yuexi-reply-v1\n"+nonce+"\n").update(raw).digest();
  if (!timingSafeEqual(expected,Buffer.from(expectedHeader,"hex"))) throw new Error("yuexi_invalid_response");
  const result = JSON.parse(raw.toString("utf8"));
  if (!result || !["done","failed","cleared","uncertain","running","rate_limit","daily_limit",
    "request_key_conflict","conversation_busy"].includes(result.state) ||
    !(result.answer === null || typeof result.answer === "string")) throw new Error("yuexi_invalid_response");
  return {state:result.state,answer:result.answer};
}


