import test from 'node:test';
import assert from 'node:assert/strict';
import { timeRange, visibleItems, validateCabinet } from '../src/pages/ClientCabinet/cabinetData.mjs';

test('midnight and DST appointment interval is Barcelona-local', () => {
  assert.equal(timeRange({start:'2026-12-23T22:00:00Z',end:'2026-12-23T23:00:00Z'},'en'), '23:00 – Dec 24, 00:00');
  assert.equal(timeRange({start:'2026-03-29T00:00:00Z',end:'2026-03-29T02:00:00Z'},'en'),'01:00–04:00');
  assert.equal(timeRange({start:null,end:null},'en'),'');
});

test('one sorted list and distinct history, filters do not expose other group', () => {
  const first={id:'a',kind:'it',group:'upcoming',start:'2026-12-23T10:00:00Z'};
  const second={id:'b',kind:'lesson',group:'upcoming',start:'2026-12-24T10:00:00Z'};
  const pending={id:'c',kind:'it',group:'upcoming',start:null,created:'2026-12-21T11:00:00Z'};
  const old={id:'d',kind:'it',group:'history',start:'2026-12-22T10:00:00Z'};
  const items=[pending,second,old,first];
  assert.deepEqual(visibleItems(items,'upcoming','all'),[first,second,pending]);
  assert.deepEqual(visibleItems(items,'upcoming','it'),[first,pending]);
  assert.deepEqual(visibleItems(items,'history','all'),[old]);
});

test('reject invalid and private guest payloads', () => {
  const empty={csrf:'token',email:'',name:'',subscribed:false,now:'2026-12-23T12:00:00Z',items:[]};
  assert.equal(validateCabinet(empty),empty);
  assert.throws(()=>validateCabinet({...empty,items:[{id:'secret',kind:'it',group:'history',status:'done',start:null,canCancel:false,canMove:false,canReview:true}]}));
  assert.throws(()=>validateCabinet({}));
});

test('open cabinet stops offering changes when the notice boundary passes', async () => {
  const { currentItems } = await import('../src/pages/ClientCabinet/cabinetData.mjs');
  const start='2026-12-24T12:00:00Z', end='2026-12-24T13:00:00Z';
  const item={kind:'it',group:'upcoming',status:'confirmed',start,end,canCancel:true,canMove:false};
  const boundary=Date.parse(start)-86400000;
  assert.equal(currentItems([item],boundary)[0].canCancel,true);
  assert.equal(currentItems([item],boundary+1)[0].canCancel,false);
  assert.equal(currentItems([item],Date.parse(end))[0].group,'history');
  assert.equal(item.canCancel,true);
});

test('scoped cabinet rejects wrong service records, even with exact valid payload',()=>{
  const entry={id:'1',kind:'it',group:'history',status:'done',start:null,canCancel:false,canMove:false,canReview:true};
  const base={scope:'it',csrf:'csrf',email:'verified@example.test',name:'',subscribed:false,now:'2026-12-23T12:00:00Z',items:[entry]};
  assert.equal(validateCabinet(base,'it'),base);
  assert.throws(()=>validateCabinet(base,'lessons'));
  assert.throws(()=>validateCabinet({...base,items:[{...entry,kind:'lesson'}]},'it'));
  assert.throws(()=>validateCabinet({...base,scope:'lessons',items:[],profile:{address:{street:'Private'}}},'lessons'));
  assert.throws(()=>validateCabinet({...base,scope:undefined},'it'));
});

test('notification settings are versioned, validated and private',()=>{
  const base={scope:'it',csrf:'csrf',email:'verified@example.test',name:'',subscribed:false,now:'2026-12-23T12:00:00Z',items:[],notificationVersion:1};
  const prefs={reminder:true,review:false,reminderHours:24,remindersEnabled:true,enabled:true};
  assert.equal(validateCabinet({...base,notifications:prefs},'it').notifications,prefs);
  assert.throws(()=>validateCabinet(base,'it'));
  assert.throws(()=>validateCabinet({...base,notifications:{...prefs,reminderHours:99}},'it'));
  assert.throws(()=>validateCabinet({...base,notifications:{...prefs,reminder:'false'}},'it'));
  assert.throws(()=>validateCabinet({...base,email:'',notifications:prefs},'it'));
  assert.equal(validateCabinet({...base,email:''},'it').email,'');
});
