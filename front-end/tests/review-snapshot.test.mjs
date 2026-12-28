import test from 'node:test';
import assert from 'node:assert/strict';
import { reviewsUrl, parsePublishedReviews, snapshotPage, getPublishedReviews } from '../src/api/publishedReviews.mjs';

const now=Date.now();
const items=[5,1,3,4,5,2].map((rating,i)=>({id:i+1,rating,format:i%2?'remote':'visit',
  name:'Public',text:'Good 🙂\nSecond paragraph',date:new Date(now-i*1000).toISOString(),email:'private@example.test'}));
const group=(entries,complete=true,distribution=Object.fromEntries([1,2,3,4,5].map(n=>[n,entries.filter(x=>x.rating===n).length])))=>{
  const total=Object.values(distribution).reduce((a,b)=>a+b,0);
  return {total,average:total?Object.entries(distribution).reduce((sum,[n,v])=>sum+Number(n)*v,0)/total:null,
    distribution,complete,items:entries};
};
const payload=()=>({version:1,publishedAt:now,it:group(items),lessons:group([])});

test('public review copy is an independent sibling of the existing snapshot',()=>{
  assert.equal(reviewsUrl('https://res.cloudinary.com/test/raw/upload/portfolio-data-v1.json?a=1'),
    'https://res.cloudinary.com/test/raw/upload/portfolio-reviews-v1.json');
  assert.equal(reviewsUrl('https://test:secret@cdn.example/portfolio-data-v1.json'),null);
  assert.equal(reviewsUrl('http://cdn.example/portfolio-data-v1.json'),null);
  assert.equal(reviewsUrl('https://cdn.example/unrelated.json'),null);
});
test('projection, emoji, separate services and pagination/filter parity',()=>{
  const parsed=parsePublishedReviews(payload(),'it',now);
  assert.equal(parsed.total,6);
  assert.equal(parsed.items[0].text,items[0].text);
  assert.equal(Object.hasOwn(parsed.items[0],'email'),false);
  assert.equal(parsePublishedReviews(payload(),'lesson',now).total,0);
  assert.equal(snapshotPage(parsed).items.length,4);
  assert.deepEqual(snapshotPage(parsed,{sort:'low',page:2}).items.map(x=>x.rating),[5,5]);
  assert.equal(snapshotPage(parsed,{rating:'5',format:'visit'}).count,2);
  assert.equal(snapshotPage(parsed,{rating:'5',page:99}).page,1);
});
test('invalid, future, inconsistent and duplicate copies rejected',()=>{
  for (const change of [
    p=>p.version=2,p=>p.publishedAt=now+300001,p=>p.it.total++,
    p=>p.it.distribution[1]++,p=>p.it.average=4.9,p=>p.it.items[1]=p.it.items[0],
    p=>p.it.items[0]={...p.it.items[0],format:'callback'},p=>p.it.complete=false,
  ]){
    const p=structuredClone(payload());change(p);
    assert.equal(parsePublishedReviews(p,'it',now),null);
  }
  assert.equal(parsePublishedReviews(payload(),'unknown',now),null);
});
test('large snapshot does not present partial filtered results as complete',()=>{
  const many=Array.from({length:500},(_,i)=>({...items[0],id:i+1}));
  const parsed=parsePublishedReviews({version:1,publishedAt:now,it:group(many,false,{1:0,2:0,3:0,4:0,5:501})},'it',now);
  assert.equal(snapshotPage(parsed).total,501);
  assert.equal(snapshotPage(parsed,{page:1}),null);
});
test('fetch omits credentials, bypasses cache, handles missing and aborted copy',async()=>{
  const controller=new AbortController();
  const configured='https://cdn.example/portfolio-data-v1.json';
  const fetcher=async(url,options)=>{
    assert.equal(url,'https://cdn.example/portfolio-reviews-v1.json');
    assert.equal(options.credentials,'omit');assert.equal(options.cache,'no-store');
    return {ok:true,json:async()=>payload()};
  };
  assert.equal((await getPublishedReviews('it',controller.signal,{configured,fetcher})).total,6);
  assert.equal(await getPublishedReviews('it',controller.signal,{configured,fetcher:async()=>({ok:false})}),null);
  controller.abort();
  assert.equal(await getPublishedReviews('it',controller.signal,{configured,fetcher}),null);
});

test('half-star ratings: distribution, filters, sorting and legacy snapshots',()=>{
  const half=[5,4.5,4.5,1.5,1].map((rating,i)=>({id:i+1,rating,format:'remote',name:'Public',text:'Fine',
    date:new Date(now-i*1000).toISOString()}));
  const distribution=Object.fromEntries([1,1.5,2,2.5,3,3.5,4,4.5,5].map(n=>[n,half.filter(x=>x.rating===n).length]));
  const parsed=parsePublishedReviews({version:1,publishedAt:now,it:group(half,true,distribution),lessons:group([])},'it',now);
  assert.equal(parsed.total,5);
  assert.ok(Math.abs(parsed.average-(5+4.5+4.5+1.5+1)/5)<1e-9);
  assert.equal(snapshotPage(parsed,{rating:'4.5'}).count,2);
  assert.equal(snapshotPage(parsed,{rating:'4'}).count,0);
  assert.deepEqual(snapshotPage(parsed,{sort:'low'}).items.map(x=>x.rating),[1,1.5,4.5,4.5]);
  // Copies published before half stars only have whole-number keys and still load.
  const legacy=parsePublishedReviews(payload(),'it',now);
  assert.equal(legacy.distribution[4.5],0);
  assert.equal(legacy.distribution[5],2);
  // Invalid steps and out-of-range values are rejected.
  for (const bad of [0.5,4.3,5.5,'4.5',NaN]) {
    const p=structuredClone({version:1,publishedAt:now,it:group(half,true,distribution),lessons:group([])});
    p.it.items[0].rating=bad;
    assert.equal(parsePublishedReviews(p,'it',now),null,String(bad));
  }
});
