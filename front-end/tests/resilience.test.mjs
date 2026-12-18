import test from 'node:test';
import assert from 'node:assert/strict';
import { retryRead, isTransientReadError } from '../src/api/retryRead.mjs';
import { projectCatalog, savePublicCatalog, readPublicCatalog } from '../src/api/publicCatalogCache.mjs';

const http = status => ({ response: { status } });
test('Render 503/502/network failure recovers automatically', async () => {
  let calls = 0;
  let time = 0;
  const failures = [http(503), http(502), {code:'ERR_NETWORK'}];
  const value = await retryRead(async () => {
    if (calls < failures.length) throw failures[calls++];
    calls++;
    return 'ready';
  }, { now: () => time, wait: async ms => { time += ms; } });
  assert.equal(value, 'ready');
  assert.equal(calls, 4);
  assert.equal(time, 25000);
});
test('cold start: retry after 50 seconds of 503', async () => {
  let time = 0;
  const result = await retryRead(async ({timeout}) => {
    assert.ok(timeout <= 100000 - time);
    if (time < 50000) throw http(503);
    return 'ready';
  }, {now:()=>time,wait:async ms=>{time+=ms;}});
  assert.equal(result,'ready'); assert.equal(time,55000);
});
test('never retries unavailable / forbidden / throttled content or invalid JSON', async () => {
  for (const error of [http(400),http(401),http(403),http(404),http(429),new Error('bad response')]) {
    let calls=0;
    await assert.rejects(retryRead(async()=>{calls++;throw error;},{wait:async()=>assert.fail('retry')}));
    assert.equal(calls,1);
    assert.equal(isTransientReadError(error),false);
  }
});
test('aborts on navigation, including during delay', async () => {
  const controller = new AbortController();
  let calls=0;
  const pending = retryRead(async()=>{calls++;throw http(503);},{signal:controller.signal});
  setTimeout(()=>controller.abort(),10);
  await assert.rejects(pending,{name:'AbortError'});
  assert.equal(calls,1);
});
test('bounded deadline gives final request only remaining time', async () => {
  let time=0;
  const timeouts=[];
  await assert.rejects(retryRead(async ({timeout})=>{timeouts.push(timeout);time+=timeout;throw {code:'ECONNABORTED'};},
    {now:()=>time,wait:async ms=>{time+=ms;}}));
  assert.deepEqual(timeouts,[65000,32000]); assert.equal(time,100000);
});
test('catalogue allowlist excludes private / live data including nested fields', () => {
  const lessons = projectCatalog('lessons',{directions:[{id:1,source:'en',target:'es',intro:'public',exercises:[{answer:'example'}],email:'private'}],slots:[1],reviews:['private']});
  assert.deepEqual(lessons,{directions:[{id:1,source:'en',target:'es',intro:'public',exercises:[]}]});
  const data = {services:[{id:1,title:'public',audience:'both',skills:['networks'],examples:[{title:'Project',slug:'project',password:'secret'}]}],cases:[],page:null,csrf:'secret',reviews:['private'],slots:['time'],email:'private'};
  assert.deepEqual(projectCatalog('it',data),{services:[{id:1,title:'public',audience:'both',skills:['networks'],examples:[{title:'Project',slug:'project'}]}],cases:[],page:null});
  const map=new Map(),storage={getItem:k=>map.get(k),setItem:(k,v)=>map.set(k,v)};
  savePublicCatalog('it','en',data,storage);
  assert.ok(readPublicCatalog('it','en',storage));
  assert.equal(readPublicCatalog('it','es',storage),null);
  assert.equal(readPublicCatalog('it','en',storage,Date.now()+86400001),null);
  savePublicCatalog('it','en',{...data,services:[]},storage);
  assert.deepEqual(readPublicCatalog('it','en',storage).services,[]);
});
