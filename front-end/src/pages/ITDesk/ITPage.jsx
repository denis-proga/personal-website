import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import api, {clientSessionChangeKey} from '../../api/client';
import resilientGet from '../../api/resilientGet';
import { getPublishedCatalogue, preferPublishedCatalogue } from '../../api/publishedCatalog.mjs';
import { readPublicCatalogRecord, savePublicCatalog, clearPublicCatalog } from '../../api/publicCatalogCache.mjs';
import { isTransientReadError } from '../../api/retryRead.mjs';
import useReconnect from '../../hooks/useReconnect';
import InquiryForm from './InquiryForm';
import CallbackForm from './CallbackForm';
import UnreadBadge from '../../components/ClientUpdates/UnreadBadge';
import ClientAuth from '../../components/ClientAuth/ClientAuth';
import LanguageMenu from './LanguageMenu';
import WeeklyCalendar from './WeeklyCalendar.jsx';
import PublicReviews from '../../components/ClientReviews/PublicReviews';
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
  const location=useLocation(), navigate=useNavigate();
  const bookingLink=useRef(false);
  const [result,setResult]=useState(null);
  const [cachedResult,setCachedResult]=useState(null);
  const [account,setAccount]=useState({email:'',items:[]});
  const [retry,setRetry]=useState(0);
  const [scheduleRevision,setScheduleRevision]=useState(0);
  const [catalogLoading,setCatalogLoading]=useState(true);
  const [accountLoading,setAccountLoading]=useState(true);
  const [loadError,setLoadError]=useState(false);
  const [accountError,setAccountError]=useState(false);
  const [accountReady,setAccountReady]=useState(false);
  const [audience,setAudience]=useState('all');
  const [query,setQuery]=useState('');
  const [panel,setPanel]=useState('');
  const [initial,setInitial]=useState({});
  const [authDraft,setAuthDraft]=useState(null);
  const [helpDraft,setHelpDraft]=useState({});
  const helpHeading=useRef(null);
  const [receipt,setReceipt]=useState('');
  const [routeFallback,setRouteFallback]=useState(false);
  const [message,setMessage]=useState('');
  const [fieldErrors,setFieldErrors]=useState({});
  function clearFieldError(field){setFieldErrors(prev=>{if(!field)return {};if(!prev[field])return prev;const next={...prev};delete next[field];return next;});}
  const [busy,setBusy]=useState(false);
  const [authCooldown,setAuthCooldown]=useState(0);
  const [waiting,setWaiting]=useState(false);
  const dialog=useRef(null), lock=useRef(false), token=useRef('');
  const connection=useRef(null), pending=useRef(null), intent=useRef(null);
  const sessionEpoch=useRef(0);
  useEffect(()=>()=>{pending.current?.abort();},[]);
  useEffect(()=>{
    function clearPrivate(){
      sessionEpoch.current++;
      pending.current?.abort();
      lock.current=false;setBusy(false);setWaiting(false);
      dialog.current?.close();setPanel('');setAuthDraft(null);setHelpDraft({});setInitial({});
      setAccount({email:'',items:[]});setAccountReady(false);setAccountLoading(true);
      setReceipt('');setRouteFallback(false);setMessage('');setFieldErrors({});intent.current=null;
      setRetry(v=>v+1);
    }
    const changed=e=>{if(e.key===clientSessionChangeKey('it'))clearPrivate();};
    const restored=e=>{if(e.persisted)clearPrivate();};
    window.addEventListener('storage',changed);window.addEventListener('pageshow',restored);
    return ()=>{window.removeEventListener('storage',changed);window.removeEventListener('pageshow',restored);};
  },[]);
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
    const catalogRead=get('it/',{...config,params:{lang}}).then(catalog=>{
      if(controller.signal.aborted)return;
      allowSnapshot=false;
      token.current=catalog.csrf; setResult({lang,data:catalog}); setCachedResult(null);
      savePublicCatalog('it',lang,catalog);return catalog;
    }).catch(error=>{
      if(controller.signal.aborted)return;
      if(!isTransientReadError(error)){allowSnapshot=false;clearPublicCatalog('it',lang);setCachedResult(null);}
      setLoadError(true);
    }).finally(()=>{if(!controller.signal.aborted)setCatalogLoading(false);});
    const accountRead=get('it/mine/',config).then(mine=>{
      if(!controller.signal.aborted){setAccount(mine);setAccountReady(true);return mine;}
    }).catch(()=>{if(!controller.signal.aborted){setAccountReady(false);setAccountError(true);}}).finally(()=>{if(!controller.signal.aborted)setAccountLoading(false);});
    const current={settled:false};
    current.promise=Promise.all([catalogRead,accountRead]).then(([catalog,mine])=>{
      current.settled=true;
      return catalog&&mine?{catalog,mine}:null;
    });
    connection.current=current;
    return ()=>controller.abort();
  },[lang,retry]);
  const data = result?.lang === lang ? result.data : null;
  const cached = cachedResult?.lang === lang ? cachedResult.data : null;
  const displayData = data || cached;
  const onlineReady = !!data && accountReady && !loadError && !accountError && !catalogLoading && !accountLoading;
  const connectionError = loadError || accountError;
  useReconnect(connectionError && !busy, () => setRetry(r => r+1));
  useEffect(()=>{
    const restore=()=>{if(document.visibilityState==='visible'&&!panel&&!lock.current&&accountReady&&account.email)setRetry(v=>v+1);};
    document.addEventListener('visibilitychange',restore);return ()=>document.removeEventListener('visibilitychange',restore);
  },[panel,accountReady,account.email]);
  async function refresh(){const epoch=sessionEpoch.current;const mine=await get('it/mine/');if(epoch!==sessionEpoch.current)return {email:'',items:[]};setAccount(mine);setAccountReady(true);return mine;}
  function open(which, values={}){
    if(which==='start')intent.current=null;
    setAuthDraft(null);setInitial(values);setHelpDraft({});setMessage('');setFieldErrors({});setPanel(which);
    if(!dialog.current.open)dialog.current.showModal();
  }
  useEffect(()=>{
    if(new URLSearchParams(location.search).get('book')==='1'&&!bookingLink.current&&dialog.current){
      bookingLink.current=true;
      open('start');
      navigate('/it',{replace:true});
    }
  },[location.search]);
  async function post(path, fields, success){
    if(lock.current)return;
    const controller=new AbortController();
    pending.current=controller;
    lock.current=true;setBusy(true);setMessage('');setFieldErrors({});
    let accepted=false, sending=false;
    try{
      let live={catalog:data,mine:account};
      if(!onlineReady){
        setWaiting(true);setMessage('it.waitingServer');
        if(connection.current && !connection.current.settled){
          live=await Promise.race([connection.current.promise,new Promise(resolve=>{
            controller.signal.addEventListener('abort',()=>resolve(null),{once:true});
          })]);
        }else{
          // Retry reads, never a possibly accepted mutation.
          const [catalog,mine]=await Promise.all([
            get('it/',{signal:controller.signal,params:{lang}}),
            get('it/mine/',{signal:controller.signal})
          ]);
          live={catalog,mine};
          if(!controller.signal.aborted){
            token.current=catalog.csrf;setResult({lang,data:catalog});setAccount(mine);
            setAccountReady(true);setLoadError(false);setAccountError(false);
            setCatalogLoading(false);setAccountLoading(false);setCachedResult(null);
            savePublicCatalog('it',lang,catalog);
          }
        }
        if(controller.signal.aborted)return;
        if(!live){setMessage('connection.unavailable');return;}
        setMessage('');setWaiting(false);
      }
      if(controller.signal.aborted)return;
      if(path==='inquiry'){
        const catalog=live.catalog;
        if(catalog.bookingProtectionVersion===1 && !live.mine.email){
          setAuthDraft({email:String(fields.email||'').trim()});return;
        }
        // Don't silently downgrade a scheduling/address request to a
        // legacy preference if the API changed while the form was open.
        if(booking && catalog.bookingVersion!==1 && fields.mode!=='callback'){
          setMessage('it.validation.scheduleChanged');return;
        }
        if(live.mine.email && live.mine.email.toLowerCase()!==String(fields.email||'').trim().toLowerCase()){
          setMessage('it.validation.accountChanged');return;
        }
        path=catalog.bookingVersion===1?'it/request-v4/':catalog.requestFormVersion===3?'it/request-v3/':catalog.requestVersion===2?'it/request-v2/':'it/request/';
        if(path==='it/request-v4/'){
          const fingerprint=JSON.stringify(fields);
          if(intent.current?.fingerprint!==fingerprint)intent.current={fingerprint,key:crypto.randomUUID()};
          fields={...fields,request_key:intent.current.key};
        }
      }
      if(['it/login/','it/verify/'].includes(path)&&live.mine.email){
        setMessage('it.validation.accountChanged');return;
      }
      sending=true;
      const response=await api.post(path,new URLSearchParams(fields),{headers:{'X-CSRFToken':token.current},timeout:65000,signal:controller.signal});
      accepted=true;
      if(path==='it/request-v4/' || path.startsWith('it/cancel/'))setScheduleRevision(v=>v+1);
      if(response.data.csrf)token.current=response.data.csrf;
      if(!controller.signal.aborted)await success(response.data,path);
    }catch(error){
      if(controller.signal.aborted)return;
      if(accepted){
        setAccountReady(false);setAccountError(true);
        setMessage('connection.acceptedRefresh');
        return;
      }
      const status=error.response?.status;
      if(path==='it/login/'&&status===429){const seconds=Number(error.response?.data?.retryAfter);setAuthCooldown(Date.now()+(Number.isFinite(seconds)&&seconds>0?Math.min(seconds,86400):60)*1000);}
      if(!sending){setMessage('connection.unavailable');return;}
      const protectionCode=error.response?.data?.code;
      if(path.startsWith('it/request') && protectionCode==='bookingAuth'){
        setAccount({email:'',items:[]});setAuthDraft({email:String(fields.email||'').trim()});return;
      }
      if(path.startsWith('it/request') && ['bookingDaily','bookingActive','bookingBlocked','bookingReview','bookingPaused'].includes(protectionCode)){
        setMessage('clientAuth.'+protectionCode);return;
      }
      if(['it/request-v3/','it/request-v4/'].includes(path)){
        if(status===400 || status===409){
          const known=new Set(['required','invalid','email','tooLong','chooseTime','futureTime','phone','unavailable','timeUnavailable','routeTooFar','routeTimeUnavailable','provinceUnknown','provinceNotServed']);
          const fields=error.response?.data?.errors;
          if(fields&&typeof fields==='object')setFieldErrors(Object.fromEntries(Object.entries(fields).filter(([key])=>key!=='__all__').map(([key,code])=>[key,known.has(code)?code:'invalid'])));
          setMessage('it.validation.review');
        }else setMessage(({403:'it.validation.session',429:'it.validation.rate'})[status] || 'it.validation.unconfirmed');
      }else if(path==='it/verify/' && status===400){setMessage('clientAuth.invalidCode');}
      else if(['it/login/','it/verify/'].includes(path)&&status===403){setMessage('clientAuth.accessDenied');}
      else setMessage(({429:'lessons.slow',503:'lessons.maildown'})[status] || 'lessons.fail');
    }finally{if(pending.current===controller){lock.current=false;setBusy(false);setWaiting(false);pending.current=null;}}
  }
  const advanced = !data || data.requestVersion === 2;
  const polished = advanced && (!data || data.requestFormVersion === 3);
  const booking = !data || data.bookingVersion === 1;
  const [booked,setBooked]=useState(false);
  useEffect(()=>{
    // Recover from a successful verification whose account refresh failed.
    if(authDraft && accountReady && account.email.toLowerCase()===authDraft.email.toLowerCase()){
      setAuthDraft(null);setMessage('clientAuth.bookingVerified');
    }
  },[authDraft,accountReady,account.email]);
  useEffect(()=>{
    if(authDraft){helpHeading.current?.focus();dialog.current.scrollTop=0;}
  },[authDraft]);
  function sendInquiry(fields){
    return post('inquiry',fields,async (result,path)=>{
      setBooked(path==='it/request-v4/'&&fields.mode!=='callback');
      setReceipt(result.reference);setRouteFallback(result.routingState==='fallback');open('sent');await refresh();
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
        <Link className="it-my-requests" to="/it/account">{t('cabinet.title')}{accountReady&&account.email&&<UnreadBadge count={account.unreadCount}/>}</Link></nav>
    </header>
    <section className="it-hero"><div>
      {displayData?.page?.area && <p className="it-location">{displayData.page.area}</p>}
      <h1>{displayData?.page?.heading || t('it.title')}</h1>
      {displayData?.page?.introduction && <p>{displayData.page.introduction}</p>}
      <div className="it-actions"><button className="it-primary" onClick={()=>open('start')}>{t('it.start')} ↗</button>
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
          <button onClick={()=>open('start',{id:s.id,mode:s.audience==='business'?'project':'advice'})}>{t('it.start')} →</button></div>
      </details>)}</div>
    </section>
    {!!list.length && <section className="it-section"><h2>{t('it.processTitle')}</h2>
      <div className="it-process">{[1,2,3].map(step=><div className="it-step" key={step}>
        <strong>{step}. {t('it.'+(booking&&step>1?'bookingProcess':'process')+step+'Title')}</strong><p>{t('it.'+(booking&&step>1?'bookingProcess':'process')+step+'Text')}</p>
      </div>)}</div></section>}
    <WeeklyCalendar enabled={data?data.scheduleVersion===1:null} revision={scheduleRevision} connectionError={loadError} reconnect={()=>setRetry(r=>r+1)} onSelect={preferred=>open('start',{preferred})}/>
    <PublicReviews kind="it" enabled={!data||data.reviewVersion===1}/>
    {!!displayData?.cases?.length && <section className="it-section"><h2>{t('it.cases')}</h2>
      <div className="it-grid it-cases">{displayData.cases.map(p=><Link className="it-case" key={p.slug} to={'/projects/'+encodeURIComponent(p.slug)}>
        <strong>{p.title}<span aria-hidden="true">↗</span></strong>{p.description && <p>{p.description}</p>}</Link>)}</div></section>}
    <footer><Link to="/?skipIntro=1">← {t('lessons.home')}</Link><Link to="/lessons">{t('lessons.title')} ↗</Link></footer>
    <dialog ref={dialog} onCancel={e=>{if(busy)e.preventDefault();}} onClose={()=>{setPanel('');setAuthDraft(null);setMessage('');setFieldErrors({});}} onClick={e=>{if(e.target===dialog.current && !busy && !['start','callback'].includes(panel))dialog.current.close();}}>
      <div className="it-panel"><header><h2 ref={helpHeading} tabIndex={-1}>{authDraft?t('clientAuth.bookingTitle'):panel&&t('it.'+panel)}</h2><button aria-label={t('lessons.close')} disabled={busy} onClick={()=>dialog.current.close()}>×</button></header>
        {!onlineReady && !waiting && ['start','callback'].includes(panel) && <div className="it-connection-status" role="status">{t(connectionError?'connection.unavailable':'it.waitingServer')}
          {connectionError&&!busy&&<button type="button" onClick={()=>setRetry(r=>r+1)}>{t('lessons.retry')}</button>}</div>}
        {data?.bookingPaused&&['start','callback'].includes(panel)&&<p role="status" className="it-connection-status">{t('clientAuth.bookingPaused')}</p>}
        {message==='clientAuth.bookingVerified'&&<p role="status" className="it-connection-status">{t(message)}</p>}
        {(panel==='start' || panel==='callback') && <div hidden={panel==='callback'||!!authDraft}><InquiryForm initial={initial}
          services={list} slots={data?.slots||[]} contactLanguages={data?.languages||['ru','uk','en','es','de']} account={accountReady?account:{email:'',items:[]}}
          busy={busy} advanced={advanced} polished={polished} booking={booking} routingEnabled={data?.routingEnabled===true} routingProvider={data?.routingProvider} profileEnabled={!data||data.profileVersion===1} locationEnabled={!loadError&&data?.locationSearchVersion===2&&panel==='start'&&!authDraft} locationStatus={catalogLoading&&!loadError?'loading':'unavailable'} locationCsrf={token.current} ready={onlineReady} serverErrors={panel==='start'?fieldErrors:undefined} clearServer={clearFieldError} help={showHelp} send={sendInquiry}/></div>}
        {panel==='callback' && <div hidden={!!authDraft}><CallbackForm account={accountReady?account:{email:'',items:[]}} draft={helpDraft} busy={busy} polished={polished} profileEnabled={data?.profileVersion===1} serverErrors={fieldErrors} clearServer={clearFieldError} send={sendInquiry} back={returnToForm}/></div>}
        {authDraft&&<div className="dc-auth">
          <ClientAuth scope="it" post={post} busy={busy} cooldown={authCooldown} initialEmail={authDraft.email} lockedEmail
            hint={t('clientAuth.bookingHint')} onVerified={async()=>{
              const mine=await refresh();
              if(!mine.email){setMessage('clientAuth.bookingAuth');return;}
              setAuthDraft(null);setMessage('clientAuth.bookingVerified');
            }}/>
          <button type="button" disabled={busy} className="dc-auth-secondary" onClick={()=>{setAuthDraft(null);setMessage('');}}>← {t('it.returnForm')}</button>
        </div>}
        {panel==='sent' && <><p className="it-ref">#{receipt.slice(0,8)}</p><p>{t(booked?'it.bookedFollow':'it.follow')}</p>{routeFallback&&<p role="status" className="it-connection-status">{t('it.routeFallback')}</p>}<Link className="it-primary it-account-link" to="/it/account" onClick={()=>dialog.current.close()}>{t('cabinet.title')} →</Link></>}
        {message && message!=='clientAuth.bookingVerified' && <p role={message==='it.waitingServer'?'status':'alert'} className={message==='it.waitingServer'?'it-connection-status':'it-form-alert'}>{t(message)}</p>}
        {waiting&&<button type="button" onClick={()=>{pending.current?.abort();setMessage('');}}>{t('it.stopWaiting')}</button>}
      </div>
    </dialog>
  </main>;
}
