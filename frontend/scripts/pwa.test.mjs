import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';
const source=await readFile(new URL('../dist/sw.js',import.meta.url),'utf8');
const manifest=JSON.parse(await readFile(new URL('../dist/.vite/manifest.json',import.meta.url),'utf8'));
const path='/'+manifest['index.html'].file;
function harness(){
  const handlers={}, written=[], deleted=[], values=new Map([['/offline.html',new Response('offline')]]);
  const cache={match:async req=>values.get(typeof req==='string'?req:new URL(req.url).pathname),put:async(req,response)=>{written.push(req.url);values.set(new URL(req.url).pathname,response)},addAll:async()=>{}};
  let network=async()=>{throw Error('offline')};
  const origin='https://localhost:8443';
  const context={URL,Response,Request:class extends Request{constructor(url,opts){super(new URL(url,origin),opts)}},caches:{open:async()=>cache,keys:async()=>['emostock-static-old','other-app'],delete:async name=>deleted.push(name)},self:{location:{origin},clients:{claim:async()=>{}},addEventListener:(name,fn)=>handlers[name]=fn},fetch:(...args)=>network(...args)};
  vm.runInNewContext(source,context);
  function fetchEvent(url,method='GET',mode='cors'){
    let result;handlers.fetch({request:{url:origin+url,method,mode,headers:new Headers()},respondWith:promise=>{result=promise}});return result;
  }
  return {fetchEvent,written,deleted,setNetwork:fn=>network=fn,activate:()=>{let p;handlers.activate({waitUntil:v=>p=v});return p}};
}
test('worker is versioned and only explicitly built assets are cacheable',()=>{assert.match(source,/const VERSION = '[0-9a-f]{20}'/);assert.ok(source.includes(path));assert.ok(!source.includes('__EMOSTOCK_BUILD__'))});
test('private API, posts, unknown files and query strings bypass worker',()=>{const h=harness();for(const [url,method] of [['/api/bootstrap/','GET'],['/api/sales/','POST'],['/api/backups/file/download/','GET'],['/api/manifest/','GET'],['/api/login-background/?v=example','GET'],['/api/branding/login-background/','POST'],['/other/private.png','GET'],[path+'?v=1','GET'],[path,'POST']])assert.equal(h.fetchEvent(url,method),undefined);assert.deepEqual(h.written,[])});
test('offline navigation shows static recovery page without storing private data',async()=>{const h=harness();assert.equal(await(await h.fetchEvent('/','GET','navigate')).text(),'offline');assert.deepEqual(h.written,[])});
test('online navigation not cached; network failure never queues transactions',async()=>{const h=harness();h.setNetwork(async()=>new Response('online'));assert.equal(await(await h.fetchEvent('/','GET','navigate')).text(),'online');assert.deepEqual(h.written,[]);assert.equal(h.fetchEvent('/api/sales/','POST'),undefined)});
test('only successful immutable static assets are cached',async()=>{const h=harness();h.setNetwork(async()=>({ok:true,redirected:false,type:'basic',headers:new Headers({'Content-Type':'application/javascript'}),clone:()=>new Response('asset')}));await h.fetchEvent(path);assert.equal(h.written.length,1);assert.equal(await(await h.fetchEvent(path)).text(),'asset')});
test('old app caches removed without deleting other caches',async()=>{const h=harness();await h.activate();assert.deepEqual(h.deleted,['emostock-static-old'])});
