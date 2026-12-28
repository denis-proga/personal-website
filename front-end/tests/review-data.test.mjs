import test from 'node:test';
import assert from 'node:assert/strict';
import { validateReviews, isRating, readDistribution, roundToHalf, HALF_RATINGS } from '../src/components/ClientReviews/reviewData.mjs';

const page=(distribution,items=[])=>({version:1,total:items.length,count:items.length,page:1,pages:1,
  average:items.length?items.reduce((a,r)=>a+r.rating,0)/items.length:null,distribution,items});
const item=rating=>({id:1,rating,text:'Text',name:'N',format:'remote',date:'2030-01-01T10:00:00Z'});

test('rating helpers accept only half-star steps from 1 to 5',()=>{
  assert.deepEqual(HALF_RATINGS,[1,1.5,2,2.5,3,3.5,4,4.5,5]);
  for (const ok of HALF_RATINGS) assert.equal(isRating(ok),true);
  for (const bad of [0,0.5,1.2,4.75,5.5,NaN,'4']) assert.equal(isRating(bad),false);
  assert.equal(roundToHalf(4.26),4.5);assert.equal(roundToHalf(4.24),4);assert.equal(roundToHalf(4.75),5);
});
test('server pages accept half ratings and old whole-number distributions',()=>{
  const whole={1:0,2:0,3:0,4:1,5:0};
  const parsed=validateReviews({...page(whole,[item(4)]),total:1});
  assert.equal(parsed.distribution[4.5],0);
  const full=Object.fromEntries(HALF_RATINGS.map(n=>[n,n===4.5?1:0]));
  assert.equal(validateReviews(page(full,[item(4.5)])).items[0].rating,4.5);
  assert.throws(()=>validateReviews(page(full,[item(4.3)])));
  assert.equal(readDistribution({1:0,2:0,3:0,4:0,5:0,4.5:-1}),null);
});
