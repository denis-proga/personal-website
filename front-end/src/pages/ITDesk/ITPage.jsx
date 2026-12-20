import { Link } from 'react-router-dom';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import api from '../../api/client';
import resilientGet from '../../api/resilientGet';
import { getPublishedCatalogue, preferPublishedCatalogue } from '../../api/publishedCatalog.mjs';
import { readPublicCatalogRecord, savePublicCatalog, clearPublicCatalog } from '../../api/publicCatalogCache.mjs';
import { isTransientReadError } from '../../api/retryRead.mjs';
import useReconnect from '../../hooks/useReconnect';
import InquiryForm from './InquiryForm';
import CallbackForm from './CallbackForm';
import ClientDesk from './ClientDesk';
import LanguageMenu from './LanguageMenu';
import workbench from './workbench.webp';
import './it.css';

const get = (path, config) => resilientGet(path, config, data => {
  const valid = path === 'it/mine/'
    ? typeof data?.email === 'string' && Array.isArray(data?.items)
    : typeof data?.csrf === 'string' && Array.isArray(data?.services) && Array.isArray(data?.slots)
      && Array.isArray(data?.cases) && Array.isArray(data?.languages) && Array.isArray(data?.reviews)
      && data.services.every(s => Array.isArray(s.skills) && Array.isArray(s.examples));
  if (!valid) throw new Error('Invalid IT response');
  return data;
});

export default function ITPage() {
  const {t,i18n}=useTranslation();
  const lang=i18n.resolvedLanguage;
  const [result,setResult]=useState(null);
  const [cachedResult,setCachedResult]=useState(null);
  const [account,setAccount]=useState({email:'',items:[]});
  const [retry,setRetry]=useState(0);
  const [catalogLoading,setCatalogLoading]=useState(true);
  const [accountLoading,setAccountLoading]=useState(true);
  const [loadError,setLoadError]=useState(false);
  const [accountError,setAccountError]=useState(false);
  const [accountReady,setAccountReady]=useState(false);
  const [audience,setAudience]=useState('all');
  const [query,setQuery]=useState('');
  const [panel,setPanel]=useState('');
  const [initial,setInitial]=useState({});
  const [helpDraft,setHelpDraft]=useState({});
  const helpHeading=useRef(null);
  const [receipt,setReceipt]=useState('');
  const [message,setMessage]=useState('');
  const [fieldErrors,setFieldErrors]=useState({});
  function clearFieldError(field){setFieldErrors(prev=>{if(!field)return {};if(!prev[field])return prev;const next={...prev};delete next[field];return next;});}
  const [busy,setBusy]=useState(false);
  const dialog=useRef(null), lock=useRef(false), token=useRef('');
  useEffect(()=>{
    const controller=new AbortController();
    const config={signal:controller.signal};
    setLoadError(false); setAccountError(false);
    setCatalogLoading(true); setAccountLoading(true);
    let allowSnapshot = true;
    const local = readPublicCatalogRecord('it',lang);
    setCachedResult({lang, data:local?.data ?? null});
    getPublishedCatalogue('it',lang,controller.signal).then(published=>{
      if(!controller.signal.aborted && allowSnapshot && published){
        setCachedResult({lang,data:preferPublishedCatalogue(local,published).data});
      }
    });
    get('it/',{...config,params:{lang}}).then(catalog=>{
      if(controller.signal.aborted)return;
      allowSnapshot=false;
      token.current=catalog.csrf; setResult({lang,data:catalog}); setCachedResult(null);
      savePublicCatalog('it',lang,catalog);
    }).catch(error=>{
      if(controller.signal.aborted)return;
      if(!isTransientReadError(error)){allowSnapshot=false;clearPublicCatalog('it',lang);setCachedResult(null);}
      setLoadError(true);
    }).finally(()=>{if(!controller.signal.aborted)setCatalogLoading(false);});
    get('it/mine/',config).then(mine=>{
      if(!controller.signal.aborted){setAccount(mine);setAccountReady(true);}
    }).catch(()=>{if(!controller.signal.aborted){setAccountReady(false);setAccountError(true);}}).finally(()=>{if(!controller.signal.aborted)setAccountLoading(false);});
    return ()=>controller.abort();
  },[lang,retry]);
  const data = result?.lang === lang ? result.data : null;
  const cached = cachedResult?.lang === lang ? cachedResult.data : null;
  const displayData = data || cached;
  const onlineReady = !!data && accountReady && !loadError && !accountError && !catalogLoading && !accountLoading;
  const connectionError = loadError || accountError;
  useReconnect(connectionError && !busy && !panel, () => setRetry(r => r+1));
  async function refresh(){setAccount(await get('it/mine/'));}
  function open(which, values={}){
    setInitial(values);setHelpDraft({});setMessage('');setFieldErrors({});setPanel(which);
    if(!dialog.current.open)dialog.current.showModal();
  }
  async function post(path, fields, success){
    if(lock.current)return;
    if(!onlineReady){setMessage('connection.unavailable');return;}
    lock.current=true;setBusy(true);setMessage('');setFieldErrors({});
    let accepted=false;
    try{
      const response=await api.post(path,new URLSearchParams(fields),{headers:{'X-CSRFToken':token.current}});
      accepted=true;
      if(response.data.csrf)token.current=response.data.csrf;
      await success(response.data);
    }catch(error){
      if(accepted){
        setAccountReady(false);setAccountError(true);
        setMessage('connection.acceptedRefresh');
        return;
      }
      const status=error.response?.status;
      if(path==='it/request-v3/'){
        if(status===400){
          const known=new Set(['required','invalid','email','tooLong','chooseTime','futureTime','phone','unavailable']);
          const fields=error.response?.data?.errors;
          if(fields&&typeof fields==='object')setFieldErrors(Object.fromEntries(Object.entries(fields).filter(([key])=>key!=='__all__').map(([key,code])=>[key,known.has(code)?code:'invalid'])));
          setMessage('it.validation.review');
        }else setMessage(({403:'it.validation.session',429:'it.validation.rate'})[status] || 'it.validation.unconfirmed');
      }else setMessage(({429:'lessons.slow',503:'lessons.maildown'})[status] || 'lessons.fail');
    }finally{lock.current=false;setBusy(false);}
  }
  const advanced = data?.requestVersion === 2;
  const polished = advanced && data?.requestFormVersion === 3;
  function sendInquiry(fields){
    return post(polished?'it/request-v3/':advanced?'it/request-v2/':'it/request/',fields,async result=>{
      setReceipt(result.reference);open('sent');if(account.email)await refresh();
    });
  }
  useEffect(()=>{
    if(panel==='callback') helpHeading.current?.focus();
  },[panel]);
  useEffect(()=>{
    if(!Object.keys(fieldErrors).length)return;
    const first=Array.from(dialog.current?.querySelectorAll('[aria-invalid=true]')||[]).find(el=>el.getClientRects().length);
    first?.focus();
  },[fieldErrors]);
  function showHelp(draft){
    setHelpDraft({details:draft.details,name:draft.name,email:draft.email});
    setPanel('callback');setMessage('');setFieldErrors({});dialog.current.scrollTop=0;
  }
  function returnToForm(){setPanel('start');setMessage('');setFieldErrors({});dialog.current.scrollTop=0;}
  const list=displayData?.services || [];
  const matches=list.filter(s=>(audience==='all'||s.audience==='both'||s.audience===audience)
    && [s.title,...s.skills].join(' ').toLocaleLowerCase(lang).includes(query.trim().toLocaleLowerCase(lang)));
  return <main className="it-page">
    <header className="it-bar"><Link to="/?skipIntro=1"><img src="/avatar-brand.webp" alt=""/>{t('header.name')}</Link>
      <nav><LanguageMenu />
        <button className="it-my-requests" disabled={!onlineReady} onClick={()=>open('mine')}>{t('it.mine')}</button></nav>
    </header>
    <section className="it-hero"><div>
      {displayData?.page?.area && <p className="it-location">{displayData.page.area}</p>}
      <h1>{displayData?.page?.heading || t('it.title')}</h1>
      {displayData?.page?.introduction && <p>{displayData.page.introduction}</p>}
      <div className="it-actions"><button className="it-primary" disabled={!onlineReady || !list.length} onClick={()=>open('start')}>{t('it.start')} ↗</button>
        <a className="it-secondary" href="#it-catalog">{t('it.catalog')} ↓</a></div>
    </div><img className="it-art" src={workbench} alt="" width="1200" height="800" /></section>
    <section id="it-catalog" className="it-section"><h2>{t('it.catalog')}</h2>
      <div className="it-filters"><div>{['all','home','business'].map(a=><button key={a} aria-pressed={a===audience}
        onClick={()=>setAudience(a)}>{t('it.'+a)}</button>)}</div>
        <div className="it-search-wrap"><input type="search" aria-label={t('it.search')} placeholder={t('it.search')} value={query} onChange={e=>setQuery(e.target.value)} /></div></div>
      {!data && cached && <p role="status">{t('connection.cached')}</p>}
      {!onlineReady && <p role="status">{t(connectionError ? 'connection.unavailable' : 'connection.connecting')}
        {connectionError && <button onClick={()=>setRetry(r=>r+1)}>{t('lessons.retry')}</button>}</p>}
      {displayData && !matches.length && <p role="status">{t('it.noMatch')}</p>}
      <div className="it-grid">{matches.map(s=><details key={s.id} className="it-card">
        <summary><span><span className="it-scope">{t(s.audience==='both'?'it.scopeBoth':'it.'+s.audience)}</span><strong>{s.title}</strong><small>{s.skills[0]}</small></span><i aria-hidden="true">+</i></summary>
        <div><ul>{s.skills.map(skill=><li key={skill}>{skill}</li>)}</ul>
          {s.examples.map(p=><Link key={p.slug} to={'/projects/'+encodeURIComponent(p.slug)}>{p.title} ↗</Link>)}
          <button disabled={!onlineReady} onClick={()=>open('start',{id:s.id,mode:s.audience==='business'?'project':'advice'})}>{t('it.start')} →</button></div>
      </details>)}</div>
    </section>
    {!!list.length && <section className="it-section"><h2>{t('it.processTitle')}</h2>
      <div className="it-process">{[1,2,3].map(step=><div className="it-step" key={step}>
        <strong>{step}. {t('it.process'+step+'Title')}</strong><p>{t('it.process'+step+'Text')}</p>
      </div>)}</div></section>}
    {!!displayData?.cases?.length && <section className="it-section"><h2>{t('it.cases')}</h2>
      <div className="it-grid it-cases">{displayData.cases.map(p=><Link className="it-case" key={p.slug} to={'/projects/'+encodeURIComponent(p.slug)}>
        <strong>{p.title}<span aria-hidden="true">↗</span></strong>{p.description && <p>{p.description}</p>}</Link>)}</div></section>}
    {!!data?.reviews?.length && <section className="it-section"><h2>{t('lessons.reviews')}</h2>{data.reviews.map((v,i)=><blockquote key={i}>{v}</blockquote>)}</section>}
    <footer><Link to="/?skipIntro=1">← {t('lessons.home')}</Link><Link to="/lessons">{t('lessons.title')} ↗</Link></footer>
    <dialog ref={dialog} onClose={()=>{setPanel('');setMessage('');setFieldErrors({});}} onClick={e=>{if(e.target===dialog.current && !busy)dialog.current.close();}}>
      <div className="it-panel"><header><h2 ref={helpHeading} tabIndex={-1}>{panel && t('it.'+panel)}</h2><button aria-label={t('lessons.close')} onClick={()=>dialog.current.close()}>×</button></header>
        {(panel==='start' || panel==='callback') && <div hidden={panel==='callback'}><InquiryForm initial={initial}
          services={list} slots={data.slots} contactLanguages={data.languages} account={account}
          busy={busy} advanced={advanced} polished={polished} serverErrors={panel==='start'?fieldErrors:undefined} clearServer={clearFieldError} help={showHelp} send={sendInquiry}/></div>}
        {panel==='callback' && <CallbackForm account={account} draft={helpDraft} busy={busy} polished={polished} serverErrors={fieldErrors} clearServer={clearFieldError} send={sendInquiry} back={returnToForm}/>}
        {panel==='sent' && <><p className="it-ref">#{receipt.slice(0,8)}</p><p>{t('it.follow')}</p><button className="it-primary" disabled={!onlineReady} onClick={()=>open('mine')}>{t('it.mine')} →</button></>}
        {panel==='mine' && <ClientDesk account={account} services={list} post={post} busy={busy || !onlineReady} refresh={refresh}/>}
        {message && <p role="alert" className="it-form-alert">{t(message)}</p>}
      </div>
    </dialog>
  </main>;
}
