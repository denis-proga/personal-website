export function validateReviews(data) {
  const count=n=>Number.isSafeInteger(n)&&n>=0;
  if(data?.version!==1||!count(data.total)||!count(data.count)||data.count>data.total||
    !count(data.page)||data.page<1||!count(data.pages)||data.pages<1||data.page>data.pages||
    ![1,2,3,4,5].every(n=>count(data.distribution?.[n]))||
    (data.total===0?data.average!==null:!Number.isFinite(data.average)||data.average<1||data.average>5)||
    !Array.isArray(data.items)||data.items.length>4||
    !data.items.every(r=>count(r.id)&&Number.isInteger(r.rating)&&r.rating>=1&&r.rating<=5&&
      typeof r.text==='string'&&typeof r.name==='string'&&typeof r.format==='string'&&Number.isFinite(Date.parse(r.date)))) {
    throw new Error('Invalid public reviews');
  }
  return data;
}
