import test from 'node:test';
import assert from 'node:assert/strict';
import {upload,download,list,digest,MAX_ARCHIVE,key} from '../lib/starport.mjs';
import {sign} from '../lib/control-protocol.mjs';
const secret='test-only-'.repeat(5);
const data=new Uint8Array([80,75,3,4,0,255,128]);
async function request(bytes=data, options={}){
 const hash=options.hash??await digest(bytes);const stamp=options.stamp??String(Math.floor(Date.now()/1000));
 const signature=await sign(secret,'starport-upload-v1\n'+stamp+'\nPOST\n/api/starport/upload\n'+hash);
 return new Request('https://example.test/api/starport/upload',{method:'POST',body:bytes,headers:{'content-length':String(options.length??bytes.length),'x-starport-sha256':hash,'x-starport-timestamp':stamp,'x-starport-signature':options.signature??signature}});
}
function environment(){const objects=new Map();return {MIO_STARPORT_UPLOAD_SECRET:secret,BUCKET:{
 async put(k,bytes){objects.set(k,new Uint8Array(bytes));},
 async get(k){const b=objects.get(k);return b?{body:b,size:b.length}:null;},
 async list(){return {objects:[...objects].map(([k,v])=>({key:k,size:v.length})),truncated:false};}
}};}
test('signed binary upload and byte-identical private download',async()=>{
 const env=environment(),id=await digest(data);
 assert.equal((await upload(await request(),env)).status,200);
 const response=await download(env.BUCKET,id);
 assert.deepEqual(new Uint8Array(await response.arrayBuffer()),data);
 assert.equal(response.headers.get('x-archive-sha256'),id);
 assert.match(response.headers.get('cache-control'),/no-store/);
 assert.match(response.headers.get('content-disposition'),/^attachment;/);
 assert.equal((await list(env.BUCKET)).items[0].id,id);
});
test('reject unsigned, expired, corrupt and oversized uploads',async()=>{
 const env=environment();
 assert.equal((await upload(await request(data,{signature:'0'.repeat(64)}),env)).status,401);
 assert.equal((await upload(await request(data,{stamp:'1000000000'}),env)).status,401);
 assert.equal((await upload(await request(data,{hash:'0'.repeat(64)}),env)).status,400);
 assert.equal((await upload(await request(data,{length:MAX_ARCHIVE+1}),env)).status,413);
 assert.equal((await upload(await request(data,{length:4}),env)).status,413);
 assert.equal((await list(env.BUCKET)).items.length,0);
});
test('fixed identifiers, unavailable storage, and missing archive',async()=>{
 assert.throws(()=>key('../secret'));
 assert.equal((await download(environment().BUCKET,'../secret')).status,404);
 assert.equal((await download(environment().BUCKET,'a'.repeat(64))).status,404);
 assert.equal((await upload(await request(),{})).status,503);
 assert.equal((await list(null)).configured,false);
});

import {readFileSync} from 'node:fs';
import ts from 'typescript';
const actorSource=readFileSync(new URL('../lib/control-server.ts',import.meta.url),'utf8').match(/export async function actor\(request:Request\) \{[\s\S]*?\n\}/)[0].replace('export async','async');
let adapterSource=readFileSync(new URL('../lib/download-server.ts',import.meta.url),'utf8')
.replace("import {env} from 'cloudflare:workers';","const env=globalThis.__starportEnv;")
.replace("import {actor} from './control-server';","import {sha} from "+JSON.stringify(new URL('../lib/control-protocol.mjs',import.meta.url).href)+";\n"+actorSource)
.replace("'./starport.mjs'",JSON.stringify(new URL('../lib/starport.mjs',import.meta.url).href));
const ownerEnv={MIO_CONTROL_OWNER_EMAIL:'owner@example.test',...environment()};
globalThis.__starportEnv=ownerEnv;
const adapter=await import('data:text/javascript;base64,'+Buffer.from(ts.transpileModule(adapterSource,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022}}).outputText).toString('base64'));
test('list and download enforce actual owner identity before storage access',async()=>{
 for(const headers of [{},{'oai-authenticated-user-id':'other','oai-authenticated-user-email':'other@example.test'}]){
   const req=new Request('https://example.test/api/downloads',{headers});
   assert.equal((await adapter.listDownloads(req)).status,403);
   assert.equal((await adapter.downloadArchive(req,'a'.repeat(64))).status,403);
 }
 const req=new Request('https://example.test/api/downloads',{headers:{'oai-authenticated-user-id':'owner','oai-authenticated-user-email':'owner@example.test'}});
 assert.equal((await adapter.listDownloads(req)).status,200);
 assert.equal((await adapter.downloadArchive(req,'a'.repeat(64))).status,404);
});

