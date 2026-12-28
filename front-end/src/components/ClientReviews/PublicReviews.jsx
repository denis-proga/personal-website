import {useEffect,useRef,useState} from 'react';
import {Link} from 'react-router-dom';
import {useTranslation} from 'react-i18next';
import resilientGet from '../../api/resilientGet';
import {getPublishedReviews,snapshotPage} from '../../api/publishedReviews.mjs';
import {isTransientReadError} from '../../api/retryRead.mjs';
import ReviewDetail from './ReviewDetail';
import {validateReviews,HALF_RATINGS,roundToHalf} from './reviewData.mjs';
import './reviews.css';

const numberText=(n,locale)=>new Intl.NumberFormat(locale,{maximumFractionDigits:1}).format(n);
// Stars are drawn in half steps: 4.5 gives four full stars and one half star.
function Stars({value,t,locale}) {
  const shown=roundToHalf(value);
  return <span className="dc-review-stars" role="img" aria-label={t('reviews.starsValue',{value:numberText(shown,locale)})}>{[1,2,3,4,5].map(n=><span key={n} className={n<=shown?'':n-.5===shown?'half':'empty'} aria-hidden="true">★</span>)}</span>;
}
const itFormats={remote:'it.remote',visit:'it.visit',advice:'it.advice',project:'cabinet.projectTalk'};
function formatName(kind,format,t,locale){
  if(kind==='it')return t(itFormats[format]||'it.title');
  try{return new Intl.DisplayNames([locale],{type:'language'}).of(format);}catch{return t('cabinet.lessons');}
}
function ReviewIdentity({item,t,locale,kind}) {
  const name=item.name||t('reviews.anonymousClient');
  const initials=name.trim().split(/\s+/).slice(0,2).map(p=>Array.from(p)[0]||'').join('').toLocaleUpperCase(locale);
  return <div className="dc-review-identity"><span className="dc-review-avatar" aria-hidden="true">{initials}</span><div><strong>{name}</strong><small>{formatName(kind,item.format,t,locale)}</small></div></div>;
}
function ReviewFoot({item,t,locale}) {
  const date=new Intl.DateTimeFormat(locale,{dateStyle:'long',timeZone:'Europe/Madrid'}).format(new Date(item.date));
  return <div className="dc-review-foot"><small>{date}</small><span className="dc-review-verified">✓ {t('reviews.verified')}</span></div>;
}
function ReviewCard({item,t,locale,kind,onOpen}) {
  return <article className="dc-review-card">
    <ReviewIdentity {...{item,t,locale,kind}}/>
    <Stars value={item.rating} t={t} locale={locale}/><p className="dc-review-preview">{item.text}</p>
    <span className="dc-review-expand">{t('reviews.readFull')} <span aria-hidden="true">↗</span></span>
    <ReviewFoot {...{item,t,locale}}/>
    <button className="dc-review-hit" type="button" aria-haspopup="dialog"
      aria-label={t('reviews.readFull')+' · '+(item.name||t('reviews.anonymousClient'))}
      onClick={e=>onOpen(item,e.currentTarget.closest('.dc-review-card'))}/>
  </article>;
}
function Rating({data,t,locale}) {
  return <div className="dc-rating-summary"><strong>{data.average===null?'—':new Intl.NumberFormat(locale,{minimumFractionDigits:1,maximumFractionDigits:1}).format(data.average)}</strong>
    <div>{data.average!==null&&<Stars value={data.average} t={t} locale={locale}/>}<small>{t('reviews.count',{count:data.total})}</small></div></div>;
}
function useReviews(kind,enabled,query,revision=0){
  const [result,setResult]=useState(null),[decided,setDecided]=useState(false);
  const serialized=JSON.stringify(query), key=kind+':'+serialized+':'+revision;
  useEffect(()=>{
    if(!enabled)return;
    const controller=new AbortController();
    resilientGet((kind==='it'?'it':'lessons')+'/reviews/',{params:JSON.parse(serialized),signal:controller.signal},validateReviews)
      .then(data=>{if(!controller.signal.aborted){setResult({key,data});setDecided(true);}})
      .catch(error=>{if(!controller.signal.aborted){
        const permanent=!isTransientReadError(error)&&error?.message!=='Read deadline exceeded';
        setResult({key,error:true,permanent});if(permanent)setDecided(true);
      }});
    return ()=>controller.abort();
  },[kind,enabled,serialized,revision,key]);
  return {...(result?.key===key?result:{}),decided};
}

function usePublishedCopy(kind,enabled,revision){
  const [snapshot,setSnapshot]=useState(null);
  useEffect(()=>{
    setSnapshot(null);
    if(!enabled)return;
    const controller=new AbortController();
    let timer;
    getPublishedReviews(kind,controller.signal).then(result=>{
      if(!result||controller.signal.aborted)return;
      setSnapshot(result);
      // Do not store reviews in localStorage or keep an offline copy open
      // indefinitely. A hard deadline releases potentially withdrawn text.
      timer=setTimeout(()=>setSnapshot(null),5*60*1000);
    });
    return ()=>{controller.abort();clearTimeout(timer);};
  },[kind,enabled,revision]);
  return enabled?snapshot:null;
}

export default function PublicReviews({kind,enabled=true}) {
  const {t,i18n}=useTranslation();
  const locale=i18n.resolvedLanguage||'en';
  const [opened,setOpened]=useState(false);
  const [rating,setRating]=useState(''),[format,setFormat]=useState(''),[sort,setSort]=useState('recent'),[page,setPage]=useState(1);
  const [retry,setRetry]=useState(0),[listRetry,setListRetry]=useState(0);
  const [selection,setSelection]=useState(null);
  const dialog=useRef(null);
  const summary=useReviews(kind,enabled,{},retry);
  const list=useReviews(kind,enabled&&opened,{rating,format,sort,page},listRetry);
  const snapshot=usePublishedCopy(kind,enabled&&!summary.decided&&!list.decided,retry);
  const summaryData=summary.data||snapshotPage(snapshot);
  const listData=list.data||snapshotPage(snapshot,{rating,format,sort,page});
  const selectedItem=selection&&(selection.fromAll?listData?.items:summaryData?.items.slice(0,3))?.find(item=>item.id===selection.id);
  const openReview=fromAll=>(item,source)=>setSelection({id:item.id,source,fromAll});
  const options=kind==='it'?Object.keys(itFormats):['ru','uk','en','es','de'];
  function open(){
    setRating('');setFormat('');setSort('recent');setPage(1);setListRetry(n=>n+1);setOpened(true);
    dialog.current?.showModal();
  }
  if(!enabled)return null;
  const empty=<p className="dc-reviews-empty">{t('reviews.empty')}</p>;
  const unavailable=retryAction=><p className="dc-reviews-empty" role="alert">{t('connection.unavailable')} <button type="button" onClick={retryAction}>{t('lessons.retry')}</button></p>;
  return <section className={'dc-public-reviews '+(kind==='it'?'it-section':'dc-lessons-reviews')} aria-labelledby={'dc-review-title-'+kind}>
    <div className="dc-reviews-head"><div><h2 id={'dc-review-title-'+kind}>{t('reviews.title')}</h2><p>{t('reviews.subtitle')}</p></div>{summaryData&&<Rating data={summaryData} {...{t,locale}}/>}</div>
    {snapshot&&!summary.data&&<p className="dc-reviews-copy" role="status">{t('reviews.cachedCopy')}</p>}
    {!summaryData&&summary.error?unavailable(()=>setRetry(n=>n+1)):!summaryData?<p role="status">{t('connection.connecting')}</p>:summaryData.items.length?<div className="dc-reviews-grid">{summaryData.items.slice(0,3).map(item=><ReviewCard key={item.id} {...{item,t,locale,kind}} onOpen={openReview(false)}/>)}</div>:empty}
    <div className="dc-reviews-bottom"><small>{t('reviews.leaveHint')} <Link to={'/'+(kind==='it'?'it':'lessons')+'/account?tab=history'}>{t('cabinet.writeReview')}</Link></small><button type="button" disabled={!summaryData?.total} onClick={open}>{t('reviews.all')} →</button></div>
    <dialog ref={dialog} className="dc-reviews-dialog" aria-label={t('reviews.allTitle')} onClick={e=>{if(e.target===dialog.current)dialog.current.close();}} onClose={()=>{setOpened(false);setRetry(n=>n+1);}}>
      <div className="dc-reviews-overlay">
        <header><h2>{t('reviews.allTitle')}</h2><button className="dc-reviews-close" type="button" aria-label={t('lessons.close')} onClick={()=>dialog.current.close()}>×</button></header>
        {(listData||summaryData)&&<div className="dc-ratings-overview"><Rating data={listData||summaryData} {...{t,locale}}/><div className="dc-rating-bars">
          {[...HALF_RATINGS].reverse().map(n=>{const d=listData||summaryData;return <div key={n}><span>{numberText(n,locale)} ★</span><span className="dc-rating-bar"><i style={{width:(d.total?d.distribution[n]/d.total*100:0)+'%'}}/></span><span>{d.distribution[n]}</span></div>;})}
        </div></div>}
        {snapshot&&!list.data&&<p className="dc-reviews-copy" role="status">{t('reviews.cachedCopy')}</p>}
        <div className="dc-reviews-filters">
          <select aria-label={t('reviews.ratingFilter')} value={rating} onChange={e=>{setPage(1);setRating(e.target.value);}}><option value="">{t('reviews.allRatings')}</option>{[...HALF_RATINGS].reverse().map(n=><option key={n} value={String(n)}>{t('reviews.starsValue',{value:numberText(n,locale)})}</option>)}</select>
          <select aria-label={t('reviews.formatFilter')} value={format} onChange={e=>{setPage(1);setFormat(e.target.value);}}><option value="">{t('reviews.allFormats')}</option>{options.map(v=><option key={v} value={v}>{formatName(kind,v,t,locale)}</option>)}</select>
          <select aria-label={t('reviews.sort')} value={sort} onChange={e=>{setPage(1);setSort(e.target.value);}}>{['recent','low','high'].map(v=><option key={v} value={v}>{t('reviews.'+v)}</option>)}</select>
          {listData&&<small>{t('reviews.found',{count:listData.count})}</small>}
        </div>
        {!listData&&list.error?unavailable(()=>setListRetry(n=>n+1)):!listData?<p role="status">{t('connection.connecting')}</p>:listData.items.length?<div className="dc-reviews-grid dc-reviews-all">{listData.items.map(item=><ReviewCard key={item.id} {...{item,t,locale,kind}} onOpen={openReview(true)}/>)}</div>:<p className="dc-reviews-empty">{t('reviews.noResults')}</p>}
        {listData&&listData.pages>1&&<nav className="dc-reviews-pagination" aria-label={t('reviews.pages')}><button type="button" disabled={listData.page<=1} onClick={()=>setPage(listData.page-1)}>← {t('reviews.back')}</button><small>{listData.page} / {listData.pages}</small><button type="button" disabled={listData.page>=listData.pages} onClick={()=>setPage(listData.page+1)}>{t('reviews.next')} →</button></nav>}
      </div>
    </dialog>
    <ReviewDetail selection={selection} item={selectedItem} t={t} onClose={()=>setSelection(null)}>
      {selectedItem&&<>
        <ReviewIdentity item={selectedItem} {...{t,locale,kind}}/>
        <Stars value={selectedItem.rating} t={t} locale={locale}/>
        <div className="dc-review-detail-text" tabIndex={0}>{selectedItem.text}</div>
        <ReviewFoot item={selectedItem} {...{t,locale}}/>
      </>}
    </ReviewDetail>
  </section>;
}
