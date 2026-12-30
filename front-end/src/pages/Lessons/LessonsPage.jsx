import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import api, {clientSessionChangeKey} from '../../api/client';
import resilientGet from '../../api/resilientGet';
import { getPublishedCatalogue, preferPublishedCatalogue } from '../../api/publishedCatalog.mjs';
import { readPublicCatalog, readPublicCatalogRecord, savePublicCatalog, clearPublicCatalog } from '../../api/publicCatalogCache.mjs';
import { isTransientReadError } from '../../api/retryRead.mjs';
import useReconnect from '../../hooks/useReconnect';
import LanguageMenu from '../ITDesk/LanguageMenu';
import SlotPicker from './SlotPicker';
import WeeklyCalendar from '../ITDesk/WeeklyCalendar';
import PublicReviews from '../../components/ClientReviews/PublicReviews';
import UnreadBadge from '../../components/ClientUpdates/UnreadBadge';
import ClientAuth from '../../components/ClientAuth/ClientAuth';
import CardDeck, { CARDS } from './CardDeck';
import LanguageSelect from './LanguageSelect';
import './lessons.css';
import './lessonSchedule.css';

const get = (path, signal) => resilientGet('lessons/' + path, { signal }, data => {
  const valid = path === 'session/'
    ? typeof data?.csrf === 'string' && Array.isArray(data?.bookings)
    : Array.isArray(data?.directions) && Array.isArray(data?.slots) && Array.isArray(data?.reviews)
      && data.directions.every(d => Array.isArray(d.exercises));
  if (!valid) throw new Error('Invalid lessons response');
  return data;
});

const LANGUAGES = ['es', 'uk', 'ru', 'de', 'en'];
const cardKey = 'deniscodes.lessons.card';
function savedCard() {
  try { const card = localStorage.getItem(cardKey); return CARDS.includes(card) ? card : ''; } catch { return ''; }
}

export default function LessonsPage() {
  const { t, i18n } = useTranslation();
  const label = key => t('lessons.' + key);
  const locale = i18n.resolvedLanguage || 'en';
  const names = new Intl.DisplayNames([locale], { type: 'language' });
  const location=useLocation(), navigate=useNavigate();
  const bookingLink=useRef(false);
  const [catalog, setCatalog] = useState(null);
  const [session, setSession] = useState(null);
  const [cached, setCached] = useState(() => readPublicCatalog('lessons'));
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [sessionLoading, setSessionLoading] = useState(true);
  const [catalogError, setCatalogError] = useState(false);
  const [sessionError, setSessionError] = useState(false);
  const [sourceChoice, setSource] = useState('');
  const [targetChoice, setTarget] = useState('');
  const [pickedCard, setPickedCard] = useState(savedCard);
  // A new site language starts again from its own default pair.
  useEffect(()=>{setSource('');setTarget('');},[locale]);
  const [panel, setPanel] = useState('');
  const [notice, setNotice] = useState('');
  const [acceptedRefresh, setAcceptedRefresh] = useState(false);
  const [busy, setBusy] = useState(false);
  const [authCooldown,setAuthCooldown]=useState(0);
  const [attempt, setAttempt] = useState(0);
  const [child, setChild] = useState(false);
  const [learnerDrafts,setLearnerDrafts]=useState({self:'',child:''});
  const [selfTouched,setSelfTouched]=useState(false);
  const learner=child?learnerDrafts.child:selfTouched?learnerDrafts.self:session?.email?(session.profile?.name||'').slice(0,80):'';
  function setLearner(value){
    if(!child)setSelfTouched(true);
    setLearnerDrafts(d=>({...d,[child?'child':'self']:value}));
  }
  const [slot, setSlot] = useState('');
  const [askTime, setAskTime] = useState('');
  const dialog = useRef(null);
  const lock = useRef(false);
  const pending=useRef(null),sessionEpoch=useRef(0);
  useEffect(()=>{
    function clearPrivate(){
      sessionEpoch.current++;
      pending.current?.abort();lock.current=false;setBusy(false);
      setSession(null);setSessionLoading(true);setPanel('');setNotice('');
      setLearnerDrafts({self:'',child:''});setSelfTouched(false);setSlot('');
      dialog.current?.close();setAttempt(n=>n+1);
    }
    const changed=e=>{if(e.key===clientSessionChangeKey('lessons'))clearPrivate();};
    const restored=e=>{if(e.persisted)clearPrivate();};
    window.addEventListener('storage',changed);window.addEventListener('pageshow',restored);
    return ()=>{pending.current?.abort();window.removeEventListener('storage',changed);window.removeEventListener('pageshow',restored);};
  },[]);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setCatalogError(false); setSessionError(false);
    setCatalogLoading(true); setSessionLoading(true);
    let allowSnapshot = true;
    const local = readPublicCatalogRecord('lessons');
    getPublishedCatalogue('lessons','',signal).then(published=>{
      if (!signal.aborted && allowSnapshot && published) setCached(preferPublishedCatalogue(local,published).data);
    });
    get('', signal).then(c => {
      if (signal.aborted) return;
      allowSnapshot = false;
      savePublicCatalog('lessons', '', c);
      setCatalog(c); setCached(null);
    }).catch(error => {
      if (signal.aborted) return;
      if (!isTransientReadError(error)) { allowSnapshot = false; clearPublicCatalog('lessons'); setCached(null); }
      setCatalogError(true);
    }).finally(() => { if (!signal.aborted) setCatalogLoading(false); });
    get('session/', signal).then(s => {
      if (!signal.aborted) setSession(s);
    }).catch(() => { if (!signal.aborted) setSessionError(true); }).finally(() => { if (!signal.aborted) setSessionLoading(false); });
    return () => controller.abort();
  }, [attempt]);

  const onlineReady = Boolean(catalog && session && !catalogError && !sessionError && !catalogLoading && !sessionLoading);
  const connectionError = catalogError || sessionError;
  useReconnect(connectionError && !busy && !panel, () => setAttempt(n => n + 1));
  useEffect(()=>{const restore=()=>{if(document.visibilityState==='visible'&&!panel&&!lock.current&&session?.email)setAttempt(v=>v+1);};document.addEventListener('visibilitychange',restore);return()=>document.removeEventListener('visibilitychange',restore);},[panel,session?.email]);
  const directions = (catalog || cached)?.directions || [];
  // Every language can be chosen; explanations start in the language of the site.
  const source = LANGUAGES.includes(sourceChoice) ? sourceChoice : LANGUAGES.includes(locale) ? locale : 'en';
  const options = directions.filter(d => d.source === source);
  const target = targetChoice || options[0]?.target || (source === 'es' ? 'en' : 'es');
  // Missing when this pair is not open for booking in the admin.
  const direction = options.find(d => d.target === target);
  const languageName = code => { const name = names.of(code); return name.charAt(0).toLocaleUpperCase(locale) + name.slice(1); };
  const languageOptions = LANGUAGES.map(value => ({ value, name: languageName(value) }));
  const pair = languageName(source) + ' → ' + languageName(target);
  const title = label('title');
  // A short title stays on one line; otherwise its longest word sets the size.
  const titleFit = title.length <= 13 ? title.length : Math.max(...title.split(' ').map(word => word.length));
  function showCard(card) {
    setPickedCard(card);
    try { localStorage.setItem(cardKey, card); } catch { /* the card still turns */ }
  }
  function choosePair(nextSource, nextTarget) {
    // Choosing the language of the other list swaps the two.
    if (nextSource === nextTarget) { if (nextSource === source) nextSource = target; else nextTarget = source; }
    setSource(nextSource); setTarget(nextTarget);
    if (nextTarget !== target) showCard(nextTarget);
  }
  // The calendar gives a Barcelona wall time, '2027-01-07 17:00'.
  function askAbout(preferred) {
    const [day, time] = preferred.split(' ');
    const date = new Intl.DateTimeFormat(locale, {weekday:'long',day:'numeric',month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(day + 'T12:00:00Z'));
    open('ask'); setAskTime(date + ', ' + time);
  }
  function open(which) {
    setAskTime('');
    setNotice(''); setAcceptedRefresh(false); setPanel(which);
    if (!dialog.current.open) dialog.current.showModal();
  }
  useEffect(()=>{
    if(new URLSearchParams(location.search).get('book')==='1' && onlineReady && directions.length && !bookingLink.current){
      bookingLink.current=true;
      open(direction?'book':'ask');
      navigate('/lessons',{replace:true});
    }
  },[location.search,onlineReady,direction,directions.length]);
  async function submit(path, fields, success) {
    if (lock.current || !onlineReady) return;
    const controller=new AbortController(),epoch=sessionEpoch.current;
    pending.current=controller;
    lock.current = true; setBusy(true); setNotice('');
    let accepted = false;
    try {
      const response = await api.post('lessons/' + path, new URLSearchParams(fields), {headers:{'X-CSRFToken':session.csrf},signal:controller.signal});
      accepted = true;
      if(controller.signal.aborted||epoch!==sessionEpoch.current)return;
      if(path!=='login/'){const s = await get('session/',controller.signal);if(controller.signal.aborted||epoch!==sessionEpoch.current)return;setSession(s);}
      if (success) await success(response.data);
    } catch (e) {
      if(controller.signal.aborted||epoch!==sessionEpoch.current)return;
      if (accepted) {
        // The server already acknowledged the write. Do not invite a second
        // submission merely because the follow-up read failed.
        dialog.current.close();
        setPanel('');
        setSession(null); setSessionError(true);
        setAcceptedRefresh(true);
        return;
      }
      const status = e.response?.status;
      if(path==='login/'&&status===429){const seconds=Number(e.response?.data?.retryAfter);setAuthCooldown(Date.now()+(Number.isFinite(seconds)&&seconds>0?Math.min(seconds,86400):60)*1000);}
      const protectionCode=e.response?.data?.code;
      if(['bookingAuth','bookingDaily','bookingActive','bookingBlocked','bookingReview','bookingPaused'].includes(protectionCode)){
        setNotice('clientAuth.'+protectionCode);return;
      }
      setNotice(path==='verify/'&&status===400?'clientAuth.invalidCode':(['login/','verify/'].includes(path)&&status===403)?'clientAuth.accessDenied':(({409:'conflict',429:'slow',503:'maildown'})[status] || 'fail'));
      if (status === 409) { setSlot(''); get('').then(setCatalog).catch(() => {}); }
    } finally { if(pending.current===controller){lock.current = false; setBusy(false);pending.current=null;} }
  }
  async function afterBooking() {
    setSlot('');setLearnerDrafts({self:'',child:''});setSelfTouched(false); dialog.current.close(); navigate('/lessons/account');
  }
  function authForm() {
    return <ClientAuth post={(path,fields,success)=>submit(path.replace(/^lessons\//,''),fields,success)}
      busy={busy} cooldown={authCooldown} onVerified={()=>{}}/>;
  }

  return <main className="lessons-page">
    <header className="lesson-bar"><Link to="/?skipIntro=1"><img src="/avatar-brand.webp" alt="" />{t('header.name')}</Link>
      <nav><LanguageMenu/>
        <Link className="lesson-account-link" to="/lessons/account">{t('cabinet.title')}{session?.email&&<UnreadBadge count={session.unreadCount}/>}</Link></nav>
    </header>
    <div className="lesson-hero"><section style={{'--title-fit':titleFit}}><h1>{title}</h1>
      <p className="lesson-lead">{label('lead')}</p>
      {direction?.intro && <p className="lesson-intro">{direction.intro}</p>}
      <div className="lesson-selectors">
        <LanguageSelect label={label('target')} value={target} options={languageOptions} onChange={code => choosePair(source, code)}/>
        <LanguageSelect label={label('source')} value={source} options={languageOptions} onChange={code => choosePair(code, target)}/>
      </div>
      <div className="lesson-start">
        {(!catalog || directions.length > 0) && <button type="button" className="lesson-primary" disabled={!onlineReady} onClick={() => open(direction ? 'book' : 'ask')}>{label('bookLesson')}</button>}
        <button type="button" className="lesson-link" onClick={() => open('level')}>{label('checkLevel')}</button>
      </div>
      {acceptedRefresh && <p role="status">{t('connection.acceptedRefresh')}</p>}
      {!catalog && cached && <p role="status">{t('connection.cached')}</p>}
      {!onlineReady && <p role="status">{t(connectionError ? 'connection.unavailable' : 'connection.connecting')}
        {connectionError && <button onClick={() => setAttempt(n => n+1)}>{label('retry')}</button>}</p>}
      {catalog && !directions.length && <p role="status">{label('none')}</p>}
    </section>
      <CardDeck card={pickedCard || target} still={!pickedCard} onChange={showCard}/></div>
    <WeeklyCalendar enabled={catalog ? true : null} revision={0} connectionError={catalogError} reconnect={() => setAttempt(n => n + 1)}
      hint="lessons.scheduleHint" onSelect={onlineReady ? askAbout : undefined}/>
    <PublicReviews kind="lesson" enabled={!catalog||catalog.reviewVersion===1}/>
    <footer><Link to="/?skipIntro=1">← {label('home')}</Link>
      {catalog&&catalog.reviewVersion!==1&&<button disabled={catalogLoading||catalogError} onClick={()=>open('reviews')}>{label('reviews')}</button>}
      <button disabled={!onlineReady} onClick={()=>open('ask')}>{label('ask')} ↗</button></footer>
    <dialog ref={dialog} data-panel={panel || undefined} aria-labelledby="lesson-dialog-title" onClose={() => {setPanel('');setNotice('');}} onClick={e => {if(e.target === dialog.current && !busy) dialog.current.close();}}>
      <div className="lesson-panel"><header><h2 id="lesson-dialog-title">{panel && label(panel === 'ask' && askTime ? 'bookLesson' : panel)}</h2><button aria-label={label('close')} onClick={() => dialog.current.close()}>×</button></header>
      {panel === 'level' && <><p>{label('levelText')}</p>
        {(!catalog || directions.length > 0) && <button type="button" className="lesson-primary" disabled={!onlineReady} onClick={() => open(direction ? 'book' : 'ask')}>{label('bookLesson')}</button>}</>}
      {panel === 'reviews' && (catalog.reviews.length ? catalog.reviews.map((v,i) => <blockquote key={i}>{v}</blockquote>) : <p>{label('emptyReviews')}</p>)}
      {panel === 'ask' && <form onSubmit={e => {e.preventDefault();const f=e.currentTarget;submit('feedback/',new FormData(f),() => {f.reset();setNotice('saved');});}}>
        {!session.email && <label>Email<input name="email" type="email" required /></label>}
        <label>{label('question')}<textarea name="text" maxLength="2000" required defaultValue={askTime ? pair + '\n' + askTime + '\n' : directions.length && !direction ? pair + '\n' : ''} /></label>
        {askTime && <small className="lesson-cancellation-note">{label('requestNote')}</small>}<button disabled={busy}>{label('send')}</button></form>}
      {panel === 'book' && direction && <>
        <p>{pair}</p><div className="lesson-actions">{['self','child'].map((x,i) =>
          <button key={x} aria-pressed={child === Boolean(i)} onClick={() => setChild(Boolean(i))}>{label(x)}</button>)}</div>
        <label>{label('name')}<input list="lesson-learners" maxLength="80" value={learner} onChange={e => setLearner(e.target.value)} /></label><datalist id="lesson-learners">{[...new Set(session.bookings.map(b => b.learner))].map(n => <option key={n}>{n}</option>)}</datalist>
        {catalog.bookingPaused&&<p role="status">{t('clientAuth.bookingPaused')}</p>}
        <SlotPicker slots={catalog.slots} value={slot} onChange={setSlot} locale={locale} label={label} />
        {slot&&<small className="lesson-cancellation-note">{t('cabinet.cancellationPolicy')}</small>}
        {slot && (!session.email ? authForm() : <button disabled={busy || !learner.trim()}
          onClick={() => submit('bookings/',{direction:direction.id,slot,learner,child,language:i18n.resolvedLanguage||'en'},afterBooking)}>{label('confirm')}</button>)}</>}
      {notice && <p role={notice.startsWith('clientAuth.')?'alert':'status'} className={notice.startsWith('clientAuth.')?'dc-auth-alert':undefined}>{notice.startsWith('clientAuth.')?t(notice):label(notice)}</p>}</div>
    </dialog>
  </main>;
}
