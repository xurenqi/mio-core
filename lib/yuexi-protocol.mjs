const keyPattern = /^[A-Za-z0-9_-]{8,80}$/;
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


