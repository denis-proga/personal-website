import {useEffect,useRef,useState} from 'react';
import {Link} from 'react-router-dom';
import {useTranslation} from 'react-i18next';
import resilientGet from '../../api/resilientGet';
import {validateReviews} from './reviewData.mjs';
import './reviews.css';

function Stars({value,t}) {
  return <span className="dc-review-stars" role="img" aria-label={t('reviews.stars',{count:Math.round(value)})}>{[1,2,3,4,5].map(n=><span key={n} className={n<=Math.round(value)?'':'empty'}>★</span>)}</span>;
}
const itFormats={remote:'it.remote',visit:'it.visit',advice:'it.advice',project:'cabinet.projectTalk'};
function formatName(kind,format,t,locale){
  if(kind==='it')return t(itFormats[format]||'it.title');
  try{return new Intl.DisplayNames([locale],{type:'language'}).of(format);}catch{return t('cabinet.lessons');}
}
function ReviewCard({item,t,locale,kind}) {
  const name=item.name||t('reviews.anonymousClient');
  const initials=name.trim().split(/\s+/).slice(0,2).map(p=>Array.from(p)[0]||'').join('').toLocaleUpperCase(locale);
  const date=new Intl.DateTimeFormat(locale,{dateStyle:'long',timeZone:'Europe/Madrid'}).format(new Date(item.date));
  return <article className="dc-review-card">
    <div className="dc-review-identity"><span className="dc-review-avatar" aria-hidden="true">{initials}</span><div><strong>{name}</strong><small>{formatName(kind,item.format,t,locale)}</small></div></div>
    <Stars value={item.rating} t={t}/><p>{item.text}</p>
    <div className="dc-review-foot"><small>{date}</small><span className="dc-review-verified">✓ {t('reviews.verified')}</span></div>
  </article>;
}
function Rating({data,t,locale}) {
  return <div className="dc-rating-summary"><strong>{data.average===null?'—':new Intl.NumberFormat(locale,{minimumFractionDigits:1,maximumFractionDigits:1}).format(data.average)}</strong>
    <div>{data.average!==null&&<Stars value={data.average} t={t}/>}<small>{t('reviews.count',{count:data.total})}</small></div></div>;
}
function useReviews(kind,enabled,query,revision=0){
  const [data,setData]=useState(null),[error,setError]=useState(false);
  const serialized=JSON.stringify(query);
  useEffect(()=>{
    if(!enabled)return;
    const controller=new AbortController();
    setData(null);setError(false);
    resilientGet((kind==='it'?'it':'lessons')+'/reviews/',{params:JSON.parse(serialized),signal:controller.signal},validateReviews)
      .then(result=>{if(!controller.signal.aborted)setData(result);})
      .catch(()=>{if(!controller.signal.aborted)setError(true);});
    return ()=>controller.abort();
  },[kind,enabled,serialized,revision]);
  return {data,error};
}

export default function PublicReviews({kind,enabled}) {
  const {t,i18n}=useTranslation();
  const locale=i18n.resolvedLanguage||'en';
  const [opened,setOpened]=useState(false);
  const [rating,setRating]=useState(''),[format,setFormat]=useState(''),[sort,setSort]=useState('recent'),[page,setPage]=useState(1);
  const [retry,setRetry]=useState(0),[listRetry,setListRetry]=useState(0);
  const dialog=useRef(null);
  const summary=useReviews(kind,enabled,{},retry);
  const list=useReviews(kind,enabled&&opened,{rating,format,sort,page},listRetry);
  const options=kind==='it'?Object.keys(itFormats):['ru','uk','en','es','de'];
  function open(){
    setRating('');setFormat('');setSort('recent');setPage(1);setOpened(true);
    dialog.current?.showModal();
  }
  if(!enabled)return null;
  const empty=<p className="dc-reviews-empty">{t('reviews.empty')}</p>;
  const unavailable=retryAction=><p className="dc-reviews-empty" role="alert">{t('connection.unavailable')} <button type="button" onClick={retryAction}>{t('lessons.retry')}</button></p>;
  return <section className={'dc-public-reviews '+(kind==='it'?'it-section':'dc-lessons-reviews')} aria-labelledby={'dc-review-title-'+kind}>
    <div className="dc-reviews-head"><div><h2 id={'dc-review-title-'+kind}>{t('reviews.title')}</h2><p>{t('reviews.subtitle')}</p></div>{summary.data&&<Rating data={summary.data} {...{t,locale}}/>}</div>
    {summary.error?unavailable(()=>setRetry(n=>n+1)):!summary.data?<p role="status">{t('connection.connecting')}</p>:summary.data.items.length?<div className="dc-reviews-grid">{summary.data.items.slice(0,3).map(item=><ReviewCard key={item.id} {...{item,t,locale,kind}}/>)}</div>:empty}
    <div className="dc-reviews-bottom"><small>{t('reviews.leaveHint')} <Link to={'/account?from='+ (kind==='it'?'it':'lessons')+'&tab=history'}>{t('cabinet.writeReview')}</Link></small><button type="button" disabled={!summary.data?.total} onClick={open}>{t('reviews.all')} →</button></div>
    <dialog ref={dialog} className="dc-reviews-dialog" aria-label={t('reviews.allTitle')} onClick={e=>{if(e.target===dialog.current)dialog.current.close();}} onClose={()=>{setOpened(false);setRetry(n=>n+1);}}>
      <div className="dc-reviews-overlay">
        <header><h2>{t('reviews.allTitle')}</h2><button className="dc-reviews-close" type="button" aria-label={t('lessons.close')} onClick={()=>dialog.current.close()}>×</button></header>
        {(list.data||summary.data)&&<div className="dc-ratings-overview"><Rating data={list.data||summary.data} {...{t,locale}}/><div className="dc-rating-bars">
          {[5,4,3,2,1].map(n=>{const d=list.data||summary.data;return <div key={n}><span>{n} ★</span><span className="dc-rating-bar"><i style={{width:(d.total?d.distribution[n]/d.total*100:0)+'%'}}/></span><span>{d.distribution[n]}</span></div>;})}
        </div></div>}
        <div className="dc-reviews-filters">
          <select aria-label={t('reviews.ratingFilter')} value={rating} onChange={e=>{setPage(1);setRating(e.target.value);}}><option value="">{t('reviews.allRatings')}</option>{[5,4,3,2,1].map(n=><option key={n} value={n}>{t('reviews.stars',{count:n})}</option>)}</select>
          <select aria-label={t('reviews.formatFilter')} value={format} onChange={e=>{setPage(1);setFormat(e.target.value);}}><option value="">{t('reviews.allFormats')}</option>{options.map(v=><option key={v} value={v}>{formatName(kind,v,t,locale)}</option>)}</select>
          <select aria-label={t('reviews.sort')} value={sort} onChange={e=>{setPage(1);setSort(e.target.value);}}>{['recent','low','high'].map(v=><option key={v} value={v}>{t('reviews.'+v)}</option>)}</select>
          {list.data&&<small>{t('reviews.found',{count:list.data.count})}</small>}
        </div>
        {list.error?unavailable(()=>setListRetry(n=>n+1)):!list.data?<p role="status">{t('connection.connecting')}</p>:list.data.items.length?<div className="dc-reviews-grid dc-reviews-all">{list.data.items.map(item=><ReviewCard key={item.id} {...{item,t,locale,kind}}/>)}</div>:<p className="dc-reviews-empty">{t('reviews.noResults')}</p>}
        {list.data&&list.data.pages>1&&<nav className="dc-reviews-pagination" aria-label={t('reviews.pages')}><button type="button" disabled={list.data.page<=1} onClick={()=>setPage(list.data.page-1)}>← {t('reviews.back')}</button><small>{list.data.page} / {list.data.pages}</small><button type="button" disabled={list.data.page>=list.data.pages} onClick={()=>setPage(list.data.page+1)}>{t('reviews.next')} →</button></nav>}
      </div>
    </dialog>
  </section>;
}
