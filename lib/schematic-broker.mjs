/* Independent schematic calculations only; never dispatches shell/control jobs. */
const encoder = new TextEncoder();
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const HEX = /^[0-9a-f]{64}$/;
const REQUEST_KEY = /^[A-Za-z0-9_-]{16,80}$/;
const MAX_REQUEST = 131072, MAX_RESPONSE = 1048576;
const object = value => !!value && typeof value === 'object' && !Array.isArray(value);
function exact(value, required, optional = [], path = 'request') {
  if (!object(value) || required.some(k => !Object.hasOwn(value, k)) || Object.keys(value).some(k => !required.includes(k) && !optional.includes(k))) throw Error(`${path}: invalid fields`);
}
function integer(value, max, path) { if (!Number.isSafeInteger(value) || value < 0 || value > max) throw Error(`${path}: expected integer 0..${max}`); }
function canonical(value) {
  if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']';
  if (object(value)) return '{' + Object.keys(value).sort().map(k => JSON.stringify(k) + ':' + canonical(value[k])).join(',') + '}';
  return JSON.stringify(value);
}
function hex(bytes) { return Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2, '0')).join(''); }
async function digest(value) { return hex(await crypto.subtle.digest('SHA-256', encoder.encode(value))); }
async function sign(secret, value) {
  const key = await crypto.subtle.importKey('raw', encoder.encode(secret), {name:'HMAC', hash:'SHA-256'}, false, ['sign']);
  return hex(await crypto.subtle.sign('HMAC', key, encoder.encode(value)));
}
async function verify(secret, value, signature) {
  if (!HEX.test(signature || '')) return false;
  const key = await crypto.subtle.importKey('raw', encoder.encode(secret), {name:'HMAC', hash:'SHA-256'}, false, ['verify']);
  return crypto.subtle.verify('HMAC', key, Uint8Array.from(signature.match(/../g), b => parseInt(b, 16)), encoder.encode(value));
}
function bytes(value) { return encoder.encode(value).byteLength; }
function json(value, status = 200) { return Response.json(value, {status, headers:{'Cache-Control':'no-store, private', 'X-Content-Type-Options':'nosniff'}}); }
function expr(value, path, depth = 0) {
  if (depth > 64) throw Error(`${path}: expression depth exceeds 64`);
  if (!object(value) || Object.keys(value).length !== 1) throw Error(`${path}: expected one contact, series or parallel`);
  if (Object.hasOwn(value, 'contact')) {
    if (typeof value.contact !== 'string' || !value.contact.trim()) throw Error(`${path}.contact: expected contact ID`);
    return;
  }
  const kind = Object.keys(value)[0];
  if (!['series','parallel'].includes(kind) || !Array.isArray(value[kind]) || value[kind].length < 2) throw Error(`${path}: series/parallel needs at least two items; use a direct contact for one item`);
  value[kind].forEach((child, i) => expr(child, `${path}.${kind}[${i}]`, depth + 1));
}
export function validateRequest(args) {
  exact(args, ['request_key','operation','model'], ['events','time_us','include_svg','include_trace']);
  if (!REQUEST_KEY.test(args.request_key)) throw Error('request_key: expected 16..80 letters, digits, underscore or hyphen');
  if (!['validate','simulate'].includes(args.operation)) throw Error('operation: expected validate or simulate');
  let encoded;
  try { encoded = JSON.stringify(args); } catch { throw Error('request: must be JSON'); }
  if (bytes(encoded) > MAX_REQUEST) throw Error('request: maximum 128 KiB');
  const model = args.model;
  if (!object(model)) throw Error('model: expected object');
  if (Object.hasOwn(model, '_grid')) throw Error('model._grid: compile the edited wiring to rungs before AI calculation; stale rungs are not accepted');
  if (model.voltage !== 'DC24V') throw Error('model.voltage: only DC24V is supported');
  for (const [key, limit] of [['devices',128],['contacts',512],['rungs',128]]) {
    if (!Array.isArray(model[key]) || model[key].length > limit) throw Error(`model.${key}: expected array with at most ${limit} items`);
  }
  model.rungs.forEach((rung, i) => { if (!object(rung)) throw Error(`model.rungs[${i}]: expected object`); expr(rung.logic, `model.rungs[${i}].logic`); });
  if (args.operation === 'validate') {
    if (Object.keys(args).some(k => !['request_key','operation','model'].includes(k))) throw Error('validate: only request_key, operation and model are accepted');
    return {request_key:args.request_key, operation:args.operation, model:JSON.parse(JSON.stringify(model))};
  }
  if (!Object.hasOwn(args, 'events') || !Object.hasOwn(args, 'time_us')) throw Error('simulate: events and time_us are required');
  integer(args.time_us, 60000000, 'time_us');
  if (!Array.isArray(args.events) || args.events.length > 500) throw Error('events: maximum 500 inputs');
  args.events.forEach((event, i) => {
    exact(event, ['time_us','device','pressed'], [], `events[${i}]`);
    integer(event.time_us, args.time_us, `events[${i}].time_us`);
    if (typeof event.device !== 'string' || !event.device.trim() || typeof event.pressed !== 'boolean') throw Error(`events[${i}]: device must be an ID and pressed must be boolean`);
  });
  for (const key of ['include_svg','include_trace']) if (Object.hasOwn(args,key) && typeof args[key] !== 'boolean') throw Error(`${key}: expected boolean`);
  return JSON.parse(JSON.stringify({...args, include_svg:args.include_svg ?? false, include_trace:args.include_trace ?? true}));
}
export function schemaInfo() {
  return {engine:'relay-v3.1', plc_scan_supported:false, stateless:true, asynchronous:true,
    limits:{max_request_bytes:MAX_REQUEST,max_time_us:60000000,max_devices:128,max_contacts:512,max_rungs:128,max_events:500,max_pending_per_owner:4,result_retention_seconds:86400},
    instructions:'Submit an independent expression project; query schematic_result until completed or failed. Pending is not execution. Not PLC scanning or real-hardware safety validation. _grid must be compiled before submission.',
    example:{voltage:'DC24V',devices:[{id:'SB1',kind:'button'},{id:'KA1',kind:'relay',operate_ms:10,release_ms:8}],contacts:[{id:'SB',device:'SB1',mode:'NO'}],rungs:[{coil:'KA1',logic:{contact:'SB'}}]}};
}
const modelSchema = {type:'object',description:'DC24V expression project with devices, contacts and rungs; no _grid. series/parallel require at least two children.',required:['voltage','devices','contacts','rungs'],properties:{voltage:{type:'string',const:'DC24V'},devices:{type:'array',maxItems:128,items:{type:'object'}},contacts:{type:'array',maxItems:512,items:{type:'object'}},rungs:{type:'array',maxItems:128,items:{type:'object'}}}};
export const SCHEMATIC_TOOLS = [
  {name:'schematic_schema',description:'Read independent relay simulation schema, example and limits. No PLC scanning or hardware control.',inputSchema:{type:'object',properties:{},additionalProperties:false},annotations:{readOnlyHint:true,destructiveHint:false,idempotentHint:true}},
  {name:'schematic_submit',description:'Queue an independent circuit validation or simulation. Returns pending and request_id, not a completed calculation. Use schematic_result for the real diagram/snapshot/trace; no website canvas changes or hardware control.',inputSchema:{type:'object',required:['request_key','operation','model'],additionalProperties:false,properties:{request_key:{type:'string',pattern:'^[A-Za-z0-9_-]{16,80}$'},operation:{type:'string',enum:['validate','simulate']},model:modelSchema,events:{type:'array',maxItems:500,items:{type:'object',required:['time_us','device','pressed'],additionalProperties:false,properties:{time_us:{type:'integer',minimum:0,maximum:60000000},device:{type:'string'},pressed:{type:'boolean'}}}},time_us:{type:'integer',minimum:0,maximum:60000000},include_svg:{type:'boolean',default:false},include_trace:{type:'boolean',default:true}}},annotations:{readOnlyHint:false,destructiveHint:false,idempotentHint:true}},
  {name:'schematic_result',description:'Read the real scoped result of a queued independent circuit calculation. Pending/running is not success; failed/expired results are not simulations.',inputSchema:{type:'object',required:['request_id'],additionalProperties:false,properties:{request_id:{type:'string',format:'uuid'}}},annotations:{readOnlyHint:true,destructiveHint:false,idempotentHint:true}},
];
const CREATE = `CREATE TABLE IF NOT EXISTS schematic_jobs (request_id TEXT PRIMARY KEY,owner_hash TEXT NOT NULL,request_key TEXT NOT NULL,request_hash TEXT NOT NULL,request_json TEXT NOT NULL,status TEXT NOT NULL,created_at INTEGER NOT NULL,expires_at INTEGER NOT NULL,lease_token TEXT,result_json TEXT,UNIQUE(owner_hash,request_key))`;
export function createBroker({db, secret, now = () => Math.floor(Date.now()/1000), uuid = () => crypto.randomUUID(), randomToken = () => { const b = new Uint8Array(32); crypto.getRandomValues(b); return hex(b); }}) {
  let ready;
  async function init() {
    if (!db) throw Error('schematic_storage_unavailable');
    if (!ready) ready = db.prepare(CREATE).run().catch(e => { ready = undefined; throw e; });
    await ready;
    const t = now();
    await db.prepare("UPDATE schematic_jobs SET status='expired',request_json='{}',result_json=NULL WHERE status IN ('pending','running') AND expires_at<=?").bind(t).run();
    await db.prepare('DELETE FROM schematic_jobs WHERE expires_at<?').bind(t-86400).run();
  }
  function ownerCheck(owner) { if (typeof owner !== 'string' || !owner || owner.length > 200) throw Error('owner_required'); }
  async function submit(owner, args) {
    ownerCheck(owner);
    const normalized = validateRequest(args), {request_key, ...request} = normalized;
    const raw = canonical(request), hash = await digest(raw), t = now();
    await init();
    let row = await db.prepare('SELECT * FROM schematic_jobs WHERE owner_hash=? AND request_key=?').bind(owner, request_key).first();
    if (!row) {
      await db.prepare("INSERT OR IGNORE INTO schematic_jobs (request_id,owner_hash,request_key,request_hash,request_json,status,created_at,expires_at) SELECT ?,?,?,?,?,'pending',?,? WHERE (SELECT count(*) FROM schematic_jobs WHERE owner_hash=? AND status IN ('pending','running') AND expires_at>?)<4").bind(uuid(),owner,request_key,hash,raw,t,t+120,owner,t).run();
      row = await db.prepare('SELECT * FROM schematic_jobs WHERE owner_hash=? AND request_key=?').bind(owner, request_key).first();
    }
    if (!row) throw Error('schematic_queue_full');
    if (row.request_hash !== hash) throw Error('request_key_conflict');
    return {request_id:row.request_id,status:row.status,expires_at:row.expires_at,engine:'relay-v3.1',message:'Use schematic_result; queued/running is not a completed simulation.'};
  }
  async function result(owner, id) {
    ownerCheck(owner);
    if (!UUID.test(id || '')) throw Error('invalid_request_id');
    await init();
    const row = await db.prepare('SELECT * FROM schematic_jobs WHERE request_id=? AND owner_hash=?').bind(id,owner).first();
    if (!row) throw Error('request_not_found');
    const output = {request_id:id,status:row.status,created_at:row.created_at,expires_at:row.expires_at,engine:'relay-v3.1'};
    if (row.result_json && ['completed','failed'].includes(row.status)) Object.assign(output, JSON.parse(row.result_json));
    return output;
  }
  async function signed(nonce, value) {
    const raw = JSON.stringify({nonce,...value});
    return new Response(raw,{headers:{'Content-Type':'application/json','Cache-Control':'no-store, private','X-Content-Type-Options':'nosniff','x-mio-schematic-signature':await sign(secret, 'mio-schematic-response-v1\n'+nonce+'\n'+raw)}});
  }
  async function machine(request) {
    if (typeof secret !== 'string' || secret.length < 32) return json({error:'schematic_not_configured'},503);
    const url = new URL(request.url);
    if (request.method !== 'POST' || url.pathname !== '/api/schematic-agent' || url.search || request.headers.has('Origin')) return json({error:'invalid_request'},403);
    if ((request.headers.get('Content-Type') || '').split(';')[0].trim().toLowerCase() !== 'application/json') return json({error:'invalid_content_type'},415);
    const t = request.headers.get('x-mio-schematic-time') || '';
    if (!/^\d{10}$/.test(t) || Math.abs(now()-Number(t)) > 90) return json({error:'unauthorized'},401);
    let raw;
    try {
      const length = request.headers.get('Content-Length');
      if (length !== null && (!/^\d+$/.test(length) || Number(length) > MAX_RESPONSE)) throw Error('size');
      const reader = request.body?.getReader();
      if (!reader) throw Error('missing');
      const chunks=[];let size=0;
      while (true) { const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>MAX_RESPONSE){await reader.cancel();throw Error('size');}chunks.push(value); }
      const data=new Uint8Array(size);let offset=0;for(const chunk of chunks){data.set(chunk,offset);offset+=chunk.length;}
      raw=new TextDecoder('utf-8',{fatal:true}).decode(data);
    } catch { return json({error:'invalid_body'},413); }
    if (!await verify(secret, 'mio-schematic-request-v1\n'+t+'\nPOST\n/api/schematic-agent\n'+raw, request.headers.get('x-mio-schematic-signature'))) return json({error:'unauthorized'},401);
    let b;
    try {
      b=JSON.parse(raw);
      if (!object(b) || !UUID.test(b.nonce || '')) throw Error('invalid_nonce');
      if (['poll','probe'].includes(b.action)) exact(b,['action','nonce']);
      else if (b.action === 'probe_result') {
        exact(b,['action','nonce','request_id']);
        if (!UUID.test(b.request_id || '')) throw Error('invalid_request_id');
      }
      else if (b.action === 'ack') {
        exact(b,['action','nonce','request_id','lease_token','result']);
        if (!UUID.test(b.request_id || '') || !HEX.test(b.lease_token || '') || !object(b.result) || typeof b.result.ok !== 'boolean') throw Error('invalid_result');
        exact(b.result,['ok',b.result.ok?'result':'error']);
        if (b.result.ok ? !object(b.result.result) : (typeof b.result.error !== 'string' || b.result.error.length > 500)) throw Error('invalid_result');
      } else throw Error('invalid_action');
    } catch { return json({error:'invalid_schema'},400); }
    await init();
    if (b.action === 'probe') {
      const model={voltage:'DC24V',devices:[{id:'SB1',kind:'button'},{id:'KA1',kind:'relay',operate_ms:10,release_ms:8}],contacts:[{id:'SB',device:'SB1',mode:'NO'},{id:'KA_NO',device:'KA1',mode:'NO'}],rungs:[{coil:'KA1',logic:{parallel:[{contact:'SB'},{contact:'KA_NO'}]}}]};
      const probe=await submit('system:probe',{request_key:'probe-'+uuid(),operation:'simulate',model,events:[{time_us:1000,device:'SB1',pressed:true},{time_us:20000,device:'SB1',pressed:false}],time_us:50000,include_svg:true,include_trace:true});
      return signed(b.nonce,{probe});
    }
    if (b.action === 'probe_result') {
      try {return signed(b.nonce,{probe:await result('system:probe',b.request_id)});}
      catch (e) {if(e.message==='request_not_found')return json({error:'request_not_found'},404);throw e;}
    }
    if (b.action === 'poll') {
      const lease=randomToken();
      const row = await db.prepare("UPDATE schematic_jobs SET status='running',lease_token=? WHERE request_id=(SELECT request_id FROM schematic_jobs WHERE status='pending' AND expires_at>? ORDER BY created_at,request_id LIMIT 1) AND status='pending' RETURNING request_id,request_json").bind(lease,now()).first();
      return signed(b.nonce,{job:row?{request_id:row.request_id,lease_token:lease,request:JSON.parse(row.request_json)}:null});
    }
    const encoded=canonical(b.result);
    const row=await db.prepare('SELECT status,lease_token,result_json FROM schematic_jobs WHERE request_id=?').bind(b.request_id).first();
    if (!row || row.lease_token !== b.lease_token || !['running','completed','failed'].includes(row.status)) return json({error:'lease_not_found'},409);
    if (row.result_json && row.result_json !== encoded) return json({error:'result_conflict'},409);
    if (!row.result_json) {
      await db.prepare("UPDATE schematic_jobs SET status=?,result_json=?,request_json='{}' WHERE request_id=? AND lease_token=? AND status='running'").bind(b.result.ok?'completed':'failed',encoded,b.request_id,b.lease_token).run();
      const saved = await db.prepare('SELECT status,lease_token,result_json FROM schematic_jobs WHERE request_id=?').bind(b.request_id).first();
      if (!saved || saved.result_json !== encoded || !['completed','failed'].includes(saved.status)) return json({error:'result_conflict'},409);
    }
    return signed(b.nonce,{accepted:true});
  }
  return {submit,result,machine};
}
