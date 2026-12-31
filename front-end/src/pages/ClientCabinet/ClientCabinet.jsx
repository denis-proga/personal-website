import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import UnreadBadge from '../../components/ClientUpdates/UnreadBadge';
import ClientAuth from '../../components/ClientAuth/ClientAuth';
import SlotPicker from '../Lessons/SlotPicker';
import WeeklyLessons, { WeeklyMark, weeklyTime } from './WeeklyLessons';
import ClientProfileForm from './ClientProfileForm';
import NotificationSettings from './NotificationSettings';
import ITMovePicker from './ITMovePicker';
import ReviewForm from '../../components/ClientReviews/ReviewForm';
import api, {clientSessionChangeKey} from '../../api/client';
import resilientGet from '../../api/resilientGet';
import { MADRID, daysUntil, timeRange, validateCabinet, visibleItems, currentItems } from './cabinetData.mjs';
import '../Lessons/onest.css';
import './cabinet.css';
import './lessonCabinet.css';

const read = (scope, lang, signal) => resilientGet(scope+'/cabinet/', {params:{lang}, signal}, data=>validateCabinet(data,scope));
const modes = {visit:'it.visit', remote:'it.remote', callback:'it.callback'};
const protectedErrors = new Set(['bookingAuth','bookingDaily','bookingActive','bookingBlocked','bookingReview','bookingMoves','bookingPaused']);

function appointmentTitle(item, t, names) {
  if (item.kind === 'lesson') {const name=names.of(item.target);return name.charAt(0).toLocaleUpperCase()+name.slice(1);}
  if (item.mode === 'advice') return t(item.consultationMode === 'home' ? 'cabinet.homeAdvice' : item.consultationMode === 'online' ? 'cabinet.onlineAdvice' : 'it.advice');
  if (item.mode === 'project') return t('cabinet.projectTalk');
  return t(modes[item.mode] || 'it.title');
}
function appointmentFormat(item, t, names) {
  if (item.kind === 'lesson') return [names.of(item.source)+' → '+names.of(item.target), item.learner,
    item.consultationMode && t(item.consultationMode === 'home' ? 'lessonForm.atHome' : 'it.onlineConsultation')].filter(Boolean).join(' · ');
  return [item.serviceTitle, item.consultationMode && t(item.consultationMode === 'home' ? 'it.homeConsultation' : 'it.onlineConsultation')].filter(Boolean).join(' · ');
}
function statusLabel(item, t) {
  return t(item.status === 'past' ? 'cabinet.past' : (item.kind === 'lesson' ? 'lessonCabinet.' : 'it.')+item.status);
}
function AppointmentDate({item, locale, t}) {
  if (!item.start) return <div className="cab-date cab-date--unset"><span aria-hidden="true">—</span><small>{t('cabinet.noTimeShort')}</small></div>;
  const d = new Date(item.start);
  const format = opts => new Intl.DateTimeFormat(locale, {timeZone:MADRID, ...opts}).format(d);
  return <div className="cab-date"><small>{format({month:'short'})}</small><strong>{format({day:'numeric'})}</strong><small>{format({weekday:'short'})}</small>{item.group==='history'&&<small>{format({year:'numeric'})}</small>}</div>;
}
function UpdateSummary({unread,t}) {
  if(!unread?.count)return null;
  return <div className="cab-unread-summary"><UnreadBadge count={unread.count}/><span>{unread.events.map(event=>t('updates.event.'+event)).join(' · ')}</span></div>;
}
function ReviewPanel({item,t,open}) {
  if(item.group!=='history')return null;
  const state=item.review ? item.review==='published'?'cabinet.reviewPublished':item.review==='hidden'?'reviews.hidden':'cabinet.reviewPending'
    : item.reviewRestricted?'reviews.reviewBlocked':item.canReview?'cabinet.reviewReady'
    : item.status==='past'&&item.reviewNeedsCompletion?'cabinet.reviewAwaitingCompletion':'';
  if(!state)return null;
  return <section className={'cab-review-panel'+(item.canReview?' cab-review-panel--ready':'')} aria-label={t('cabinet.reviewHeading')}>
    <span className="cab-review-icon" aria-hidden="true">☆</span>
    <div><strong>{t('cabinet.reviewHeading')}</strong><p className={item.review?'cab-review-status':undefined}>{t(state)}</p></div>
    {item.canReview&&<button type="button" className="cab-primary" onClick={()=>open('review',item)}>{t('cabinet.writeReview')}</button>}
  </section>;
}
function Appointment({item, locale, t, names, open, next, weekly, canRepeat}) {
  const active=item.group==='upcoming';
  const booked=active && Boolean(item.start);
  const showActions = active && (item.canCancel || booked);
  return <article className={'cab-booking'+(next?' cab-booking--next':'')}>
    <AppointmentDate item={item} locale={locale} t={t}/>
    <div className="cab-booking-body">
      <div className="cab-booking-top"><div className="cab-heading">
        <div className={'cab-kind cab-kind--'+item.kind}><span aria-hidden="true"/>{t(item.kind==='it'?'cabinet.it':next?'lessonCabinet.next':'cabinet.lessons')}{next?' · '+daysUntil(item.start,next,locale):''}</div>
        <h3>{appointmentTitle(item,t,names)}</h3>
      </div><span className={'cab-status cab-status--'+item.status}>{item.status==='confirmed' || item.status==='done' ? '✓ ' : ''}{statusLabel(item,t)}</span></div>
      <p className="cab-meta">{item.start ? <strong>{timeRange(item,locale)}</strong>:<strong>{t(item.status==='cancelled'?'cabinet.noSavedTime':'cabinet.noTime')}</strong>}
        {appointmentFormat(item,t,names) && <span>{appointmentFormat(item,t,names)}</span>}</p>
      {weekly&&<WeeklyMark/>}
      <UpdateSummary unread={item.unread} t={t}/>
      {item.kind==='it'&&typeof item.reply==='string'&&item.reply.trim()&&<div className="cab-reply-preview">
        <strong>{t('cabinet.reply')}</strong><p>{item.reply}</p>
      </div>}
      {item.routeCheckPending&&active&&<p className="cab-booking-note"><span aria-hidden="true">ⓘ</span>{t('it.routeFallback')}</p>}
      <ReviewPanel {...{item,t,open}}/>
      <div className="cab-booking-actions">
        <button type="button" onClick={()=>open('details',item)}>{t('cabinet.details')}</button>
        {showActions && (item.kind==='lesson'||item.moveSupported) && booked && <button type="button" disabled={!item.canMove} onClick={()=>open('move',item)}>{t('lessons.move')}</button>}
        {canRepeat && item.canRepeat && !weekly && <button type="button" onClick={()=>open('weekly',item)}>{t('lessonCabinet.repeat')}</button>}
        {showActions && <button type="button" className="cab-danger" disabled={!item.canCancel} onClick={()=>open('cancel',item)}>{t('cabinet.cancel')}</button>}
      </div>
      {booked && !item.canCancel && <p className="cab-booking-note"><span aria-hidden="true">ⓘ</span>{t('cabinet.tooLate')}</p>}
    </div>
  </article>;
}
function Details({item, t, names, locale, open}) {
  const date = value => new Intl.DateTimeFormat(locale,{timeZone:MADRID,dateStyle:'long',timeStyle:'short',hourCycle:'h23'}).format(new Date(value));
  const address = item.address || {};
  const rows = [
    [t('cabinet.status'),statusLabel(item,t)],
    [t('cabinet.date'),item.start ? date(item.start) : t(item.status==='cancelled'?'cabinet.noSavedTime':'cabinet.noTime')],
    [t('cabinet.interval'),timeRange(item,locale)],
    [t('cabinet.duration'),item.duration ? t('cabinet.minuteCount',{count:item.duration}) : ''],
    [t('it.service'),item.serviceTitle],
    [t('it.mode'),item.consultationMode && t(item.consultationMode==='home'?item.kind==='lesson'?'lessonForm.atHome':'it.homeConsultation':'it.onlineConsultation')],
    [t(item.participants?.length?'lessonForm.adultName':'it.name'),item.participants?.length&&item.who==='me'?'':item.name],
    [t('it.phone'),item.kind==='lesson'&&item.phone],
    [t('lessonForm.who'),(item.participants||[]).map(p=>p.name+' · '+t('lessonForm.years',{count:p.age})+' · '+(p.level==='unknown'?t('lessonForm.unknownLevel'):p.level)).join('\n')],
    [t('lessons.name'),!item.participants?.length&&item.learner],
    [t('lessons.target'),item.target && names.of(item.target)],
    [t('lessons.source'),item.source && names.of(item.source)],
    [t('cabinet.audience'),item.kind==='lesson' && !item.participants?.length ? t(item.child?'lessons.child':'lessons.self') : ''],
    [t('it.visitAddress'),[address.street,address.street_number,address.city,address.province,address.postal_code,
      ...['block','staircase','floor','door'].filter(k=>address[k]).map(k=>t('it.'+k)+': '+address[k]),address.address_extra].filter(Boolean).join(', ')],
    [t('it.preferred'),item.preferred],
    [t('cabinet.created'),item.created && date(item.created)],
  ];
  return <><h3 className="cab-detail-title">{appointmentTitle(item,t,names)}</h3><UpdateSummary unread={item.unread} t={t}/>
    <dl className="cab-details">{rows.filter(([,v])=>v).map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
    {[[t('it.details'),item.details],[t('lessonForm.wishes'),item.wishes],[t('cabinet.reply'),item.reply],[t('cabinet.notes'),item.notes]].filter(([,v])=>v)
      .map(([k,v])=><section className="cab-detail-text" key={k}><h4>{k}</h4><p>{v}</p></section>)}
    <ReviewPanel {...{item,t,open}}/>
    {item.kind==='it' && item.group==='upcoming' && item.start && item.canCancel && !item.moveSupported && <p className="cab-muted">{t('cabinet.itMoveContact')}</p>}
  </>;
}

export default function ClientCabinet({scope}) {
  const query = new URLSearchParams(useLocation().search);
  const from = scope || (query.get('from')==='lessons' ? 'lessons' : 'it');
  return <ScopedCabinet key={from} from={from}/>;
}

function ScopedCabinet({from}) {
  const {t:translate,i18n}=useTranslation();
  // The lessons account speaks about lessons where IT speaks about appointments.
  const t=(key,options)=>translate(from==='lessons'&&key.startsWith('cabinet.')&&i18n.exists('lessonCabinet.'+key.slice(8))?'lessonCabinet.'+key.slice(8):key,options);
  const locale=i18n.resolvedLanguage || 'en';
  const names=new Intl.DisplayNames([locale],{type:'language'});
  const query = new URLSearchParams(useLocation().search);
  const entryTab = ['history','notifications'].includes(query.get('tab')) ? query.get('tab') : 'upcoming';
  const serviceKind = from==='it'?'it':'lesson';
  const [account,setAccount]=useState(null);
  const [loading,setLoading]=useState(true);
  const [clock,setClock]=useState(0);
  const [notice,setNotice]=useState('');
  const [tab,setTab]=useState(entryTab);
  const [modal,setModal]=useState(null);
  const [busy,setBusy]=useState(false);
  const [cooldown,setCooldown]=useState(0);
  const [slots,setSlots]=useState(null);
  const [slot,setSlot]=useState('');
  const [slotError,setSlotError]=useState(false);
  const [moveRevision,setMoveRevision]=useState(0);
  const [profileErrors,setProfileErrors]=useState({});
  const dialog=useRef(null), activeRead=useRef(null), activePost=useRef(null), lock=useRef(false), alive=useRef(false);
  const langRef=useRef(locale); langRef.current=locale;
  const csrf=useRef('');
  const readRequests=useRef(new Set());
  const readEpoch=useRef(0);
  const profileDraft=useRef(null), notificationDraft=useRef(null);
  const readAccount=useCallback(async(preserveDraft=false)=>{
    if(!preserveDraft){profileDraft.current=null;notificationDraft.current=null;}
    activeRead.current?.abort();
    const controller=new AbortController();
    activeRead.current=controller;
    setLoading(true);
    setAccount(null);
    try {
      const result=await read(from,langRef.current,controller.signal);
      if(controller.signal.aborted || !alive.current)return false;
      csrf.current=result.csrf;
      if(profileDraft.current?.email!==result.email)profileDraft.current=null;
      if(notificationDraft.current?.email!==result.email)notificationDraft.current=null;
      setClock(0);setAccount({...result, receivedAt:performance.now()});
      if(!result.email){setModal(null);setTab(entryTab);}
      return true;
    } catch {
      return false;
    } finally {
      if(!controller.signal.aborted && alive.current){setLoading(false);}
    }
  },[entryTab,from]);
  useEffect(()=>{
    setTab(entryTab);setModal(null);setNotice('');
  },[entryTab,from]);
  useEffect(()=>{
    alive.current=true;
    return ()=>{alive.current=false;activeRead.current?.abort();activePost.current?.abort();readRequests.current.forEach(c=>c.abort());};
  },[]);
  useEffect(()=>{if(!lock.current){setModal(null);readAccount(true);}},[locale,readAccount]);
  useEffect(()=>{
    if(!account?.email)return;
    const interval=setInterval(()=>setClock(performance.now()-account.receivedAt),15000);
    return ()=>clearInterval(interval);
  },[account]);
  useEffect(()=>{
    // Restore from the server on a return to this tab, including bfcache
    // restores after sign-out elsewhere. Nothing private enters localStorage.
    function restore(event){
      if(event.type==='pageshow' && !event.persisted)return;
      if(document.visibilityState==='visible' && !lock.current && (account?.email || event.type==='pageshow')){
        setModal(null);
        readAccount(event.type==='visibilitychange');
      }
    }
    function sessionChanged(event){
      if(event.key!==clientSessionChangeKey(from))return;
      activePost.current?.abort();
      readEpoch.current++;readRequests.current.forEach(c=>c.abort());
      lock.current=false;
      setBusy(false);
      setModal(null);
      setNotice('');
      setTab(entryTab);
      setProfileErrors({});
      readAccount();
    }
    document.addEventListener('visibilitychange',restore);
    window.addEventListener('pageshow',restore);
    window.addEventListener('storage',sessionChanged);
    return ()=>{document.removeEventListener('visibilitychange',restore);window.removeEventListener('pageshow',restore);window.removeEventListener('storage',sessionChanged);};
  },[readAccount,account?.email,entryTab,from]);
  useEffect(()=>{
    const d=dialog.current;
    if(modal&&!d.open)d.showModal();
    else if(!modal&&d.open)d.close();
    if(modal?.kind==='review')d.querySelector('#cab-modal-title')?.focus();
  },[modal]);

  async function post(path,fields,onSuccess){
    if(lock.current || !account)return;
    const controller=new AbortController();
    activePost.current=controller;
    lock.current=true;setBusy(true);setNotice('');
    if(path===from+'/profile/')setProfileErrors({});
    let accepted=false;
    try{
      const response=await api.post(path,new URLSearchParams(fields),{headers:{'X-CSRFToken':csrf.current},timeout:65000,signal:controller.signal});
      accepted=true;
      if(controller.signal.aborted || !alive.current)return;
      if(response.data?.csrf)csrf.current=response.data.csrf;
      if(path===from+'/login/'){
        onSuccess?.(response.data);
        return;
      }
      setModal(null);
      const refreshed=await readAccount();
      if(controller.signal.aborted || !alive.current)return;
      if(!refreshed)setNotice('connection.acceptedRefresh');
      else if(path!==from+'/verify/' && path!==from+'/logout/')setNotice(response.data?.routingState==='fallback'?'it.routeFallback':path.includes('/reviews/submit/')?'reviews.submitted':'cabinet.saved');
      if(refreshed)onSuccess?.(response.data);
    }catch(error){
      if(controller.signal.aborted || !alive.current)return;
      const status=error.response?.status, code=error.response?.data?.code;
      if(accepted){setModal(null);setNotice('connection.acceptedRefresh');return;}
      if(path===from+'/login/'&&status===429){
        const seconds=Number(error.response?.data?.retryAfter);
        setCooldown(Date.now()+(Number.isFinite(seconds)&&seconds>0?Math.min(seconds,86400):60)*1000);
      }
      if(path===from+'/verify/'&&status===400){setNotice('clientAuth.invalidCode');return;}
      if([from+'/login/',from+'/verify/'].includes(path)&&status===403){
        setNotice('clientAuth.accessDenied');await readAccount();return;
      }
      if(protectedErrors.has(code)){setNotice('clientAuth.'+code);return;}
      if(['reviewInvalid','reviewPrivacy','reviewRate','reviewBlocked','reviewNotCompleted','reviewExists'].includes(code)){
        if(['reviewBlocked','reviewNotCompleted','reviewExists'].includes(code)){setModal(null);await readAccount();}
        setNotice('reviews.'+code);return;
      }
      if(code==='profileInvalid'){
        const fields=error.response?.data?.errors||{};
        setProfileErrors(Object.fromEntries(Object.entries(fields).map(([field,value])=>[field,value==='max_length'?'tooLong':['required','phone'].includes(value)?value:'invalid'])));
        setNotice('cabinet.profileInvalid');return;
      }
      if(code==='weeklyTrusted'){setModal(null);setNotice('lessonCabinet.weeklyLater');await readAccount();return;}
      if(code==='routeTooFar'){setNotice('it.validation.routeTooFar');return;}
      if(code==='moveTimeUnavailable'){
        setNotice('cabinet.moveTimeUnavailable');setMoveRevision(n=>n+1);return;
      }
      if(status===401 || status===404 || code==='changeTooLate' || code==='appointmentChanged' || (status===409 && modal?.kind==='move')){
        setModal(null);
        setNotice(code==='changeTooLate'?'cabinet.tooLate':code==='appointmentChanged'?'cabinet.changed':status===409?'lessons.conflict':'cabinet.changed');
        await readAccount();return;
      }
      if(!status || status>=500){
        // A write might have succeeded despite a lost response. Re-read,
        // never replay the mutation or invite an immediate duplicate click.
        setModal(null);setNotice(status===503&&path===from+'/login/'?'lessons.maildown':'cabinet.uncertain');
        await readAccount();return;
      }
      setNotice(status===429?'lessons.slow':'lessons.fail');
    }finally{
      if(alive.current&&!controller.signal.aborted){lock.current=false;setBusy(false);}
    }
  }
  async function acknowledge(section,item,unread){
    if(!unread?.count || !account?.email || account.updatesVersion!==1)return;
    const controller=new AbortController(), epoch=readEpoch.current, email=account.email;
    readRequests.current.add(controller);
    try{
      await api.post(from+'/updates/read/',new URLSearchParams({section,item:item||'',through:String(unread.through)}),{
        headers:{'X-CSRFToken':csrf.current},signal:controller.signal,timeout:15000});
      if(controller.signal.aborted || !alive.current || readEpoch.current!==epoch)return;
      setAccount(prev=>{
        if(prev?.email!==email)return prev;
        if(section==='appointment')return {...prev,items:prev.items.map(row=>row.id===item && row.unread?.through<=unread.through?{...row,unread:undefined}:row)};
        const sections={...prev.sectionUpdates};if(sections[section]?.through<=unread.through)delete sections[section];
        return {...prev,sectionUpdates:sections};
      });
    }catch{/* Leave the unread count intact on any failure. */}
    finally{readRequests.current.delete(controller);}
  }
  function open(kind,item=null){setNotice('');setSlot('');setSlots(null);setSlotError(false);setModal({kind,item});
    if(kind==='details')acknowledge('appointment',item.id,item.unread);
  }
  useEffect(()=>{
    if(modal?.kind!=='move'||modal.item.kind!=='lesson'||modal.item.moveSupported)return;
    const controller=new AbortController();
    setSlots(null);
    resilientGet('lessons/',{signal:controller.signal},data=>{
      if(!Array.isArray(data?.slots))throw new Error('Invalid slots');
      return data.slots;
    }).then(data=>{
      if(!controller.signal.aborted)setSlots(data);
    }).catch(()=>{if(!controller.signal.aborted)setSlotError(true);});
    return ()=>controller.abort();
  },[modal]);
  function action(kind,item,fields={}){
    if(item.kind!==serviceKind)return;
    if(kind==='review')return post((item.kind==='it'?'it':'lessons')+'/reviews/submit/'+item.id+'/',fields);
    const path=kind==='move'&&item.kind==='lesson'&&item.moveSupported?'lessons/move/'+item.id+'/':item.kind==='it'?'it/'+kind+'/'+item.id+'/':'lessons/bookings/'+item.id+'/';
    if(kind==='move'||kind==='cancel')fields={expectedStart:item.start||'',expectedDuration:item.duration||'', ...fields};
    return post(path,item.kind==='lesson'?{action:kind,...fields}:fields);
  }
  const series=account?.weeklyVersion===1?account.series:[];
  const repeated=new Set(series.filter(s=>s.active).map(s=>s.id));
  function chooseTab(next){setTab(next);setNotice('');}
  const current=account?currentItems(account.items,Date.parse(account.now)+clock):[];
  const unreadByTab={upcoming:0,history:0,profile:account?.sectionUpdates?.profile?.count||0,notifications:account?.sectionUpdates?.notifications?.count||0};
  for(const item of current)unreadByTab[item.group]+=item.unread?.count||0;
  const totalUnread=Object.values(unreadByTab).reduce((a,b)=>a+b,0);
  const items=account?visibleItems(current,tab,serviceKind).map(item=>account.reviewVersion===1?
    {...item,reviewRestricted:item.reviewRestricted||Boolean(account.reviewsBlocked&&item.group==='history'&&item.reviewNeedsCompletion)}
    :{...item,canReview:false,reviewNeedsCompletion:false}):[];
  const reviewReady=account?.reviewVersion===1&&current.some(item=>item.group==='history'&&item.kind===serviceKind&&item.canReview);
  const initial=account?.name ? account.name.trim().split(/\s+/).slice(0,2).map(p=>p[0]).join('').toLocaleUpperCase(locale) : '@';
  const selected=modal?.item;
  const modalTitle=modal&&t({details:'cabinet.details',cancel:'cabinet.cancelTitle',move:'lessons.move',review:'cabinet.writeReview',weekly:'lessonCabinet.repeat',weeklyStop:'lessonCabinet.stopTitle',signout:'lessons.logout'}[modal.kind]);
  return <main className="cabinet-page" data-theme={from} lang={locale}>
    <div className="cab-shell">
      <header className="cab-bar"><Link className="cab-brand" to="/?skipIntro=1"><img src="/avatar-brand.webp" alt=""/>{t('header.name')}</Link>
        <div className="cab-bar-actions"><select aria-label={t('it.siteLanguage')} value={locale} onChange={e=>i18n.changeLanguage(e.target.value)}>
          {['ru','uk','en','es','de'].map(code=><option key={code} value={code}>{code==='uk'?'UA':code.toUpperCase()}</option>)}
        </select><Link className="cab-button" to={'/'+from}>← {t(from==='it'?'cabinet.backIT':'cabinet.backLessons')}</Link></div>
      </header>
      <div className="cab-titlebar"><div><h1>{t(from==='it'?'cabinet.titleIT':'cabinet.titleLessons')} <UnreadBadge count={totalUnread}/></h1></div>
        {account?.email && <Link className="cab-button cab-primary" to={'/'+from+'?book=1'}>+ {t('cabinet.book')}</Link>}</div>
      {notice && !modal && <p className="cab-notice" role="status">{t(notice)}</p>}
      {loading ? <section className="cab-state" aria-busy="true"><p role="status">{t('connection.connecting')}</p></section>
        : !account ? <section className="cab-state"><p role="alert">{t('connection.unavailable')}</p><button onClick={()=>{setNotice('');readAccount(true);}}>{t('lessons.retry')}</button></section>
        : !account.email ? <section className="cab-login"><ClientAuth scope={from} post={post} busy={busy} cooldown={cooldown} onVerified={()=>{}}/></section>
        : <div className="cab-layout"><aside className="cab-sidebar">
          <div className="cab-person"><span className="cab-avatar" aria-hidden="true">{initial}</span><div><strong>{account.name||t('cabinet.client')}</strong><small>{account.email}</small></div></div>
          <nav aria-label={t('cabinet.title')} className="cab-nav">
            {(from==='it'&&account.notificationVersion!==1?['upcoming','history','profile']:['upcoming','history','profile','notifications']).map((key,i)=><button type="button" key={key} aria-current={tab===key?'page':undefined} onClick={()=>chooseTab(key)}><span aria-hidden="true">{['▦','◷','◎','◇'][i]}</span>{t('cabinet.'+key)}<UnreadBadge count={unreadByTab[key]}/></button>)}
          </nav>
          <button type="button" className="cab-signout" onClick={()=>open('signout')} disabled={busy}><span aria-hidden="true">→</span>{t('lessons.logout')}</button>
        </aside>
        <section className="cab-content" aria-labelledby="cab-section-title">
          {account.sectionUpdates?.[tab]&&<div className="cab-section-update"><UpdateSummary unread={account.sectionUpdates[tab]} t={t}/><button type="button" onClick={()=>acknowledge(tab,'',account.sectionUpdates[tab])}>{t('updates.markRead')}</button></div>}
          {['upcoming','history'].includes(tab) ? <>
            <div className="cab-section-head"><h2 id="cab-section-title">{t('cabinet.'+(tab==='upcoming'?'nextMeetings':'history'))}</h2><small>◷ {t('it.barcelonaTime')}</small></div>
            <div className="cab-filters cab-filters--single"><small>{t('cabinet.count',{count:items.length})}</small>
              <button className="cab-refresh" type="button" disabled={busy} onClick={()=>{setNotice('');readAccount(true);}}>{t('cabinet.refresh')}</button></div>
            {tab==='upcoming'&&reviewReady&&<div className="cab-review-panel cab-review-panel--ready cab-review-banner">
              <span className="cab-review-icon" aria-hidden="true">☆</span><div><strong>{t('cabinet.reviewAvailable')}</strong></div>
              <button type="button" className="cab-primary" onClick={()=>chooseTab('history')}>{t('cabinet.history')}</button>
            </div>}
            {tab==='upcoming'&&account.weeklyVersion===1&&items.length>0&&<WeeklyLessons series={series} allowed={account.weeklyAllowed} {...{locale,names,busy}} stop={s=>open('weeklyStop',s)}/>}
            {items.length ? <div className="cab-list">{items.map((item,i)=><Appointment key={item.kind+':'+item.id} {...{item,locale,t,names,open}}
              next={from==='lessons'&&tab==='upcoming'&&i===0&&item.start?Date.parse(account.now)+clock:0} weekly={repeated.has(item.series)} canRepeat={account.weeklyAllowed===true}/>)}</div>
            : <div className="cab-empty"><div aria-hidden="true" className="cab-empty-icon">▦</div><h3>{t(tab==='upcoming'?'cabinet.emptyUpcoming':'cabinet.emptyHistory')}</h3>
              {tab==='upcoming' && <Link className="cab-button cab-primary" to={'/'+from+'?book=1'}>{t('cabinet.book')}</Link>}</div>}
            {items.length>0&&<p className="cab-time-note">{t('cabinet.allTimes')}</p>}
          </> : tab==='profile' ? <>
            <h2 id="cab-section-title">{t('cabinet.profile')}</h2>{account.profile ? <ClientProfileForm scope={from} profile={account.profile}
              email={account.email} busy={busy} errors={profileErrors} locationEnabled={account.locationSearchVersion===2} csrf={account.csrf}
              draft={profileDraft.current?.email===account.email?profileDraft.current.data:null}
              onDraft={data=>{profileDraft.current=data?{email:account.email,data}:null;}}
              save={fields=>post(from+'/profile/',fields)}
              clearAddress={()=>post(from+'/profile/',{action:'clearAddress'})}/> : <div className="cab-settings">
              {account.name&&<div className="cab-setting"><span>{t('it.name')}</span><strong>{account.name}</strong></div>}
              <div className="cab-setting"><div><strong>Email</strong><p>{account.email}</p></div><span className="cab-status cab-status--confirmed">✓ {t('cabinet.emailVerified')}</span></div>
            </div>}
          </> : <><h2 id="cab-section-title">{t('cabinet.notifications')}</h2>
            {account.notificationVersion===1&&account.notifications?<NotificationSettings scope={from} email={account.email}
              settings={account.notifications} subscribed={account.subscribed} busy={busy}
              draftData={notificationDraft.current?.email===account.email?notificationDraft.current.data:null}
              onDraft={data=>{notificationDraft.current={email:account.email,data};}}
              save={fields=>post(from+'/notifications/',fields)}/>
              : from==='lessons'?<div className="cab-settings"><label className="cab-setting"><span>{t('lessons.newsletter')}</span>
              <input type="checkbox" className="cab-toggle" disabled={busy} checked={account.subscribed} onChange={e=>post('lessons/subscription/',{enabled:e.target.checked})}/>
            </label></div>:<p className="cab-muted">{t('connection.unavailable')}</p>}</>}
        </section></div>}
      <footer className="cab-footer"><Link to="/?skipIntro=1">DenisCodes</Link><span>{t('it.barcelonaTime')} · Europe/Madrid</span></footer>
    </div>
    <dialog ref={dialog} className={'cab-dialog'+(modal?.kind==='review'?' cab-dialog--review':'')} aria-labelledby="cab-modal-title" onCancel={e=>{e.preventDefault();if(!busy)setModal(null);}} onClose={()=>{if(modal){setModal(null);setNotice('');}}}
      onClick={e=>{if(e.target===dialog.current && !busy)setModal(null);}}>
      {modal&&<div className="cab-modal-inner"><header><h2 id="cab-modal-title" tabIndex={-1}>{modalTitle}</h2><button className="cab-close" aria-label={t('lessons.close')} disabled={busy} onClick={()=>setModal(null)}>×</button></header>
        {modal.kind==='details' && <Details item={selected} {...{t,names,locale,open}}/>}
        {modal.kind==='cancel' && <><p>{t(selected.start?'cabinet.cancelWarning':'cabinet.cancelUnscheduled')}</p><div className="cab-summary"><strong>{appointmentTitle(selected,t,names)}</strong><span>{selected.start?new Intl.DateTimeFormat(locale,{timeZone:MADRID,dateStyle:'medium',timeStyle:'short'}).format(new Date(selected.start)):t('cabinet.noTime')}</span></div>
          <div className="cab-dialog-actions"><button disabled={busy} onClick={()=>setModal(null)}>{t('cabinet.keep')}</button><button className="cab-danger-solid" disabled={busy} onClick={()=>action('cancel',selected)}>{t('cabinet.confirmCancel')}</button></div></>}
        {modal.kind==='weekly' && <><div className="cab-summary"><strong>{appointmentTitle(selected,t,names)}</strong><span>{t('lessonCabinet.weekly')}: {weeklyTime(selected.start,locale)}</span></div>
          <p>{t('lessonCabinet.repeatText')}</p>
          <div className="cab-dialog-actions"><button disabled={busy} onClick={()=>setModal(null)}>{t('lessons.close')}</button><button className="cab-primary" disabled={busy}
            onClick={()=>post('lessons/weekly/start/'+selected.id+'/',{expectedStart:selected.start,expectedDuration:selected.duration})}>{t('lessonCabinet.repeatConfirm')}</button></div></>}
        {modal.kind==='weeklyStop' && <><p>{t('lessonCabinet.stopText')}</p>
          <div className="cab-dialog-actions"><button disabled={busy} onClick={()=>setModal(null)}>{t('lessons.close')}</button><button className="cab-primary" disabled={busy}
            onClick={()=>post('lessons/weekly/stop/'+selected.id+'/',{})}>{t('lessonCabinet.stop')}</button></div></>}
        {modal.kind==='move' && <><div className="cab-summary"><strong>{appointmentTitle(selected,t,names)}</strong><span>{new Intl.DateTimeFormat(locale,{timeZone:MADRID,dateStyle:'medium',timeStyle:'short'}).format(new Date(selected.start))} · {timeRange(selected,locale)}</span></div><p>{t('cabinet.moveHint')}</p><p className="cab-muted">{t('cabinet.cancellationPolicy')} {t('cabinet.moveLockHint')}</p>
          {selected.kind==='it'||selected.moveSupported?<ITMovePicker key={moveRevision} item={selected} now={account.now} busy={busy} submit={fields=>action('move',selected,fields)} close={()=>setModal(null)}/>:<>
          {slotError ? <p role="alert">{t('connection.unavailable')} <button onClick={()=>open('move',selected)}>{t('lessons.retry')}</button></p> : slots===null?<p role="status">{t('connection.connecting')}</p>:<SlotPicker slots={slots} value={slot} onChange={setSlot} locale={locale} label={key=>t('lessons.'+key)}/>}
          <div className="cab-dialog-actions"><button disabled={busy} onClick={()=>setModal(null)}>{t('lessons.close')}</button><button className="cab-primary" disabled={busy||!slot} onClick={()=>action('move',selected,{slot})}>{t('cabinet.confirmMove')}</button></div></>}</>}
        {modal.kind==='review' && <ReviewForm key={selected.kind+':'+selected.id}
          title={appointmentTitle(selected,t,names)} time={selected.start?new Intl.DateTimeFormat(locale,{timeZone:MADRID,dateStyle:'medium'}).format(new Date(selected.start))+' · '+timeRange(selected,locale):''}
          name={account?.name||selected.name||''} busy={busy} onCancel={()=>setModal(null)} onSubmit={fields=>action('review',selected,fields)}/>}
        {modal.kind==='signout' && <><p>{t('cabinet.signoutHint')}</p><div className="cab-dialog-actions"><button disabled={busy} onClick={()=>setModal(null)}>{t('lessons.close')}</button><button className="cab-primary" disabled={busy} onClick={()=>post(from+'/logout/',{})}>{t('lessons.logout')}</button></div></>}
        {notice&&<p className="cab-notice" role="alert">{t(notice)}</p>}
      </div>}
    </dialog>
  </main>;
}
