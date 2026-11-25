import {createHash, createHmac, timingSafeEqual} from "node:crypto";

const keyPattern = /^[A-Za-z0-9_-]{8,80}$/;
const identityPattern = /^[a-f0-9]{64}$/;
const operations = new Set(["chat", "clear", "status"]);

export function normalizeYuexiArguments(tool, args) {
  if (!args || typeof args !== "object" || Array.isArray(args)) throw new TypeError("invalid_arguments");
  const operation = tool === "yuexi_status" ? "status" : tool === "yuexi_chat" ? args.action : null;
  if (!operations.has(operation) || (tool === "yuexi_chat" && operation === "status")) {
    throw new TypeError("invalid_operation");
  }
  const fields = operation === "status" ? ["request_key"]
    : operation === "clear" ? ["action", "conversation_id", "request_key"]
    : ["action", "conversation_id", "message", "request_key"];
  if (Object.keys(args).length !== fields.length || fields.some(key => !Object.hasOwn(args, key)) ||
      typeof args.request_key !== "string" || !keyPattern.test(args.request_key)) {
    throw new TypeError("invalid_arguments");
  }
  if (operation === "status") return {operation, request_key: args.request_key};
  if (typeof args.conversation_id !== "string" || !keyPattern.test(args.conversation_id)) {
    throw new TypeError("invalid_conversation");
  }
  const request = {operation, request_key: args.request_key, conversation_id: args.conversation_id};
  if (operation === "clear") return request;
  if (typeof args.message !== "string" || !args.message.trim() ||
      new TextEncoder().encode(args.message).length > 4000) throw new TypeError("invalid_message");
  return {...request, message: args.message.trim()};
}

export function signedPayload(secret, owner, request, timestamp) {
  if (typeof secret !== "string" || new TextEncoder().encode(secret).length < 32 ||
      typeof owner !== "string" || !identityPattern.test(owner) ||
      !Number.isSafeInteger(timestamp)) throw new TypeError("invalid_signing_configuration");
  const body = JSON.stringify({owner, request, timestamp});
  const signature = createHmac("sha256", secret).update("mio-yuexi-task-v1\n").update(body).digest("hex");
  return {body, signature};
}

export function verifyPayload(secret, body, signature, now) {
  if (typeof secret !== "string" || new TextEncoder().encode(secret).length < 32 ||
      typeof body !== "string" || new TextEncoder().encode(body).length > 8192 ||
      typeof signature !== "string" || !identityPattern.test(signature)) return null;
  const actual = createHmac("sha256", secret).update("mio-yuexi-task-v1\n").update(body).digest();
  if (!timingSafeEqual(actual, Buffer.from(signature, "hex"))) return null;
  try {
    const envelope = JSON.parse(body);
    if (typeof envelope.owner !== "string" || !identityPattern.test(envelope.owner) || !Number.isSafeInteger(envelope.timestamp) ||
        Math.abs(now - envelope.timestamp) > 30 || Object.keys(envelope).length !== 3) return null;
    const request = envelope.request;
    if (!request || typeof request !== "object" || Array.isArray(request) || Object.hasOwn(request, "action")) return null;
    const tool = request?.operation === "status" ? "yuexi_status" : "yuexi_chat";
    const {operation, ...args} = request;
    const validated = normalizeYuexiArguments(tool, tool === "yuexi_chat" ? {...args, action: operation} : args);
    return {owner: envelope.owner, request: validated};
  } catch {
    return null;
  }
}

export function fingerprint(request) {
  return createHash("sha256").update(JSON.stringify(request)).digest("hex");
}

