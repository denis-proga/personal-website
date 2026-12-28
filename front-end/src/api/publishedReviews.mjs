import { catalogueUrl } from './publishedCatalog.mjs';
import { HALF_RATINGS, isRating, readDistribution } from '../components/ClientReviews/reviewData.mjs';

const formats = {
  it: ['remote', 'visit', 'advice', 'project'],
  lesson: ['ru', 'uk', 'en', 'es', 'de'],
};
const count = n => Number.isSafeInteger(n) && n >= 0;
const newest = (a,b) => Date.parse(b.date)-Date.parse(a.date) || b.id-a.id;

export function reviewsUrl(configured, base) {
  const url = catalogueUrl(configured, base);
  return url?.replace(/portfolio-catalogues-v1\.json$/, 'portfolio-reviews-v1.json') ?? null;
}

export function parsePublishedReviews(payload, kind, now=Date.now()) {
  if (!Object.hasOwn(formats, kind) || payload?.version!==1 ||
      !Number.isSafeInteger(payload.publishedAt) || payload.publishedAt<=0 || payload.publishedAt>now+300000) return null;
  const d=payload[kind==='it'?'it':'lessons'];
  if (!d || !count(d.total) || typeof d.complete!=='boolean' ||
      d.complete!==(d.total<=500) || !Array.isArray(d.items) ||
      d.items.length!==Math.min(d.total,500)) return null;
  const distribution=readDistribution(d.distribution);
  if (!distribution) return null;
  if (Object.values(distribution).reduce((a,b)=>a+b,0)!==d.total) return null;
  const avg=d.total?Object.entries(distribution).reduce((sum,[n,v])=>sum+Number(n)*v,0)/d.total:null;
  if (avg===null?d.average!==null:(!Number.isFinite(d.average)||Math.abs(avg-d.average)>1e-8)) return null;
  const ids=new Set(), listed=Object.fromEntries(HALF_RATINGS.map(n=>[n,0]));
  const items=[];
  for(const r of d.items) {
    if (!r || !count(r.id) || !r.id || ids.has(r.id) || !isRating(r.rating) ||
        typeof r.text!=='string' || Array.from(r.text).length>1500 || typeof r.name!=='string' ||
        Array.from(r.name).length>80 || !formats[kind].includes(r.format) ||
        typeof r.date!=='string' || !Number.isFinite(Date.parse(r.date))) return null;
    ids.add(r.id);listed[r.rating]++;
    items.push({id:r.id,rating:r.rating,text:r.text,name:r.name,format:r.format,date:r.date});
  }
  if (HALF_RATINGS.some(n=>listed[n]>distribution[n]||(d.complete&&listed[n]!==distribution[n]))) return null;
  return {total:d.total,average:avg,distribution,complete:d.complete,items:items.sort(newest),publishedAt:payload.publishedAt};
}

// An incomplete snapshot is suitable for the three-card preview only,
// never for claiming that a filtered result set is complete.
export function snapshotPage(group, query=null) {
  if (!group || (query&&!group.complete)) return null;
  const {rating='',format='',sort='recent',page=1}=query||{};
  const items=group.items.filter(r=>(!rating||r.rating===Number(rating))&&(!format||r.format===format));
  items.sort((a,b)=>(sort==='low'?a.rating-b.rating:sort==='high'?b.rating-a.rating:0)||newest(a,b));
  const count=query?items.length:group.total;
  const pages=Math.max(1,Math.ceil(count/4)), current=Math.max(1,Math.min(pages,page));
  return {version:1,total:group.total,average:group.average,distribution:group.distribution,
    count,page:current,pages,items:items.slice((current-1)*4,current*4)};
}

export async function getPublishedReviews(kind, signal, {
  configured=import.meta.env?.VITE_PORTFOLIO_SNAPSHOT_URL, fetcher=globalThis.fetch, timeout=5000,
}={}) {
  const url=reviewsUrl(configured);
  if (!url || signal?.aborted) return null;
  const controller=new AbortController(), abort=()=>controller.abort();
  signal?.addEventListener('abort',abort,{once:true});
  const timer=setTimeout(abort,timeout);
  try {
    const response=await fetcher(url,{signal:controller.signal,credentials:'omit',cache:'no-store'});
    if (!response.ok || controller.signal.aborted) return null;
    const payload=await response.json();
    return controller.signal.aborted?null:parsePublishedReviews(payload,kind);
  } catch {return null;}
  finally {clearTimeout(timer);signal?.removeEventListener('abort',abort);}
}
