// Ratings are 1, 1.5, 2 ... 5 (half-star steps, minimum one star).
export const HALF_RATINGS=[1,1.5,2,2.5,3,3.5,4,4.5,5];
export const isRating=n=>Number.isFinite(n)&&n>=1&&n<=5&&Number.isInteger(n*2);
// Snapshots written before half stars only carry whole-number buckets; missing halves are zero.
export function readDistribution(source) {
  const count=n=>Number.isSafeInteger(n)&&n>=0;
  const whole=[1,2,3,4,5];
  if(!whole.every(n=>count(source?.[n]))||!HALF_RATINGS.every(n=>source?.[n]===undefined||count(source[n])))return null;
  return Object.fromEntries(HALF_RATINGS.map(n=>[n,source[n]??0]));
}
export const roundToHalf=value=>Math.round(value*2)/2;

export function validateReviews(data) {
  const count=n=>Number.isSafeInteger(n)&&n>=0;
  if(data?.version!==1||!count(data.total)||!count(data.count)||data.count>data.total||
    !count(data.page)||data.page<1||!count(data.pages)||data.pages<1||data.page>data.pages||
    !readDistribution(data.distribution)||
    (data.total===0?data.average!==null:!Number.isFinite(data.average)||data.average<1||data.average>5)||
    !Array.isArray(data.items)||data.items.length>4||
    !data.items.every(r=>count(r.id)&&isRating(r.rating)&&
      typeof r.text==='string'&&typeof r.name==='string'&&typeof r.format==='string'&&Number.isFinite(Date.parse(r.date)))) {
    throw new Error('Invalid public reviews');
  }
  return {...data,distribution:readDistribution(data.distribution)};
}
