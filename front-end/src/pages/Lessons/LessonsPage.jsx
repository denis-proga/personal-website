import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import api, {clientSessionChangeKey} from '../../api/client';
import resilientGet from '../../api/resilientGet';
import { getPublishedCatalogue, preferPublishedCatalogue } from '../../api/publishedCatalog.mjs';
import { readPublicCatalog, readPublicCatalogRecord, savePublicCatalog, clearPublicCatalog } from '../../api/publicCatalogCache.mjs';
import { isTransientReadError } from '../../api/retryRead.mjs';
import useReconnect from '../../hooks/useReconnect';
import LanguageMenu from '../ITDesk/LanguageMenu';
import LessonBooking from './LessonBooking';
import WeeklyCalendar from '../ITDesk/WeeklyCalendar';
import PublicReviews from '../../components/ClientReviews/PublicReviews';
import UnreadBadge from '../../components/ClientUpdates/UnreadBadge';
import ClientAuth from '../../components/ClientAuth/ClientAuth';
import CardDeck, { CARDS } from './CardDeck';
import LanguageSelect from './LanguageSelect';
import './onest.css';
import './lessons.css';
import './lessonSchedule.css';
import './lessonBooking.css';

const get = (path, signal) => resilientGet('lessons/' + path, { signal }, data => {
  const valid = path === 'session/'
    ? typeof data?.csrf === 'string' && Array.isArray(data?.bookings)
    : Array.isArray(data?.directions) && Array.isArray(data?.slots) && Array.isArray(data?.reviews)
      && data.directions.every(d => Array.isArray(d.exercises));
  if (!valid) throw new Error('Invalid lessons response');
  return data;
});

const formErrors = new Set(['required','invalid','email','tooLong','chooseTime','futureTime','phone','unavailable','timeUnavailable','routeTooFar',
  'routeTimeUnavailable','provinceUnknown','provinceNotServed','age','childAge','askParent','familySize']);
const LANGUAGES = ['es', 'uk', 'ru', 'de', 'en'];
// Where the page starts for a language, when not with the first open pair.
const FIRST_TARGET = { es: 'en', uk: 'es' };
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
  const [askTime, setAskTime] = useState('');
  const [preferred, setPreferred] = useState('');
  const [draft, setDraft] = useState(0);
  const [authEmail, setAuthEmail] = useState('');
  const [fieldErrors, setFieldErrors] = useState({});
  const [routeFallback, setRouteFallback] = useState(false);
  const [scheduleRevision, setScheduleRevision] = useState(0);
  const dialog = useRef(null);
  const lock = useRef(false);
  const intent = useRef(null), heading = useRef(null);
  const pending=useRef(null),sessionEpoch=useRef(0);
  useEffect(()=>{
    function clearPrivate(){
      sessionEpoch.current++;
      pending.current?.abort();lock.current=false;setBusy(false);
      setSession(null);setSessionLoading(true);setPanel('');setNotice('');
      setAuthEmail('');setFieldErrors({});setRouteFallback(false);intent.current=null;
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
  const first = options.find(d => d.target === FIRST_TARGET[source]) || options[0];
  const target = targetChoice || first?.target || (source === 'es' ? 'en' : 'es');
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
  // Until the server knows this form, a visitor can only write a question.
  const bookable = Boolean(catalog) && catalog.lessonBookingVersion === 1;
  const closed = Boolean(catalog?.closedPairs?.some(([from, to]) => from === source && to === target));
  function book(time = '') {
    if (!bookable) { if (time) askAbout(time); else open('ask'); return; }
    intent.current = null;
    setPreferred(time); setDraft(n => n + 1); setAuthEmail(''); setFieldErrors({}); setRouteFallback(false);
    open('book');
  }
  const clearField = useCallback(field => setFieldErrors(previous => {
    if (!previous[field]) return previous;
    const next = { ...previous }; delete next[field]; return next;
  }), []);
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
    if(new URLSearchParams(location.search).get('book')==='1' && onlineReady && !bookingLink.current){
      bookingLink.current=true;
      book();
      navigate('/lessons',{replace:true});
    }
  },[location.search,onlineReady]);
  async function submit(path, fields, success) {
    if (lock.current || !onlineReady) return;
    const controller=new AbortController(),epoch=sessionEpoch.current;
    pending.current=controller;
    lock.current = true; setBusy(true); setNotice('');
    let accepted = false;
    try {
      const response = await api.post('lessons/' + path, new URLSearchParams(fields), {headers:{'X-CSRFToken':session.csrf},signal:controller.signal,timeout:65000});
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
      if (path === 'reserve/') {
        if (protectionCode === 'bookingAuth') { setSession(s => ({...s, email:'', bookings:[]})); setAuthEmail(fields.email); return; }
        const found = e.response?.data?.errors;
        if ([400,409].includes(status) && found) {
          setFieldErrors(Object.fromEntries(Object.entries(found).map(([key, code]) => [key, formErrors.has(code) ? code : 'invalid'])));
          if (status === 409) setScheduleRevision(n => n + 1);
          setNotice('it.validation.review'); return;
        }
        // The same key is sent again, so a repeat never makes a second lesson.
        if (!status || status >= 500) { setNotice('lessonForm.unconfirmed'); return; }
        if (status === 403) { setNotice('it.validation.session'); return; }
      }
      if(['bookingAuth','bookingDaily','bookingActive','bookingBlocked','bookingReview','bookingPaused'].includes(protectionCode)){
        setNotice('clientAuth.'+protectionCode);return;
      }
      setNotice(path==='verify/'&&status===400?'clientAuth.invalidCode':(['login/','verify/'].includes(path)&&status===403)?'clientAuth.accessDenied':(({409:'conflict',429:'slow',503:'maildown'})[status] || 'fail'));
    } finally { if(pending.current===controller){lock.current = false; setBusy(false);pending.current=null;} }
  }
  useEffect(() => {
    if (!Object.keys(fieldErrors).length) return;
    [...dialog.current?.querySelectorAll('[aria-invalid=true]') || []].find(node => node.getClientRects().length)?.focus();
  }, [fieldErrors]);
  useEffect(() => {
    if (authEmail || panel === 'sent') { heading.current?.focus(); dialog.current.scrollTop = 0; }
  }, [authEmail, panel]);
  function reserve(fields, email) {
    if (!session.email) { setNotice(''); setAuthEmail(email); return; }
    const fingerprint = JSON.stringify(fields);
    if (intent.current?.fingerprint !== fingerprint) intent.current = { fingerprint, key: crypto.randomUUID() };
    submit('reserve/', { ...fields, email, request_key: intent.current.key }, result => {
      setScheduleRevision(n => n + 1); setRouteFallback(result.routingState === 'fallback'); setNotice(''); setPanel('sent');
    });
  }
  function authForm() {
    return <div className="dc-auth">
      <ClientAuth post={(path,fields,success)=>submit(path.replace(/^lessons\//,''),fields,success)} busy={busy} cooldown={authCooldown}
        initialEmail={authEmail} lockedEmail hint={t('clientAuth.bookingHint')}
        onVerified={() => { setAuthEmail(''); setNotice('clientAuth.bookingVerified'); }}/>
      <button type="button" disabled={busy} className="dc-auth-secondary" onClick={()=>{setAuthEmail('');setNotice('');}}>← {t('it.returnForm')}</button>
    </div>;
  }

  const noticeDone = ['saved','clientAuth.bookingVerified'].includes(notice);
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
        <button type="button" className="lesson-primary" disabled={!onlineReady} onClick={() => book()}>{label('bookLesson')}</button>
        <button type="button" className="lesson-link" onClick={() => open('level')}>{label('checkLevel')}</button>
      </div>
      {acceptedRefresh && <p role="status">{t('connection.acceptedRefresh')}</p>}
      {!catalog && cached && <p role="status">{t('connection.cached')}</p>}
      {!onlineReady && <p role="status">{t(connectionError ? 'connection.unavailable' : 'connection.connecting')}
        {connectionError && <button onClick={() => setAttempt(n => n+1)}>{label('retry')}</button>}</p>}
    </section>
      <CardDeck card={pickedCard || target} still={!pickedCard} onChange={showCard} names={languageName}/></div>
    <WeeklyCalendar enabled={catalog ? true : null} revision={scheduleRevision} connectionError={catalogError} reconnect={() => setAttempt(n => n + 1)}
      hint="lessons.scheduleHint" onSelect={onlineReady ? book : undefined}/>
    <PublicReviews kind="lesson" enabled={!catalog||catalog.reviewVersion===1}/>
    <footer><Link to="/?skipIntro=1">← {label('home')}</Link>
      {catalog&&catalog.reviewVersion!==1&&<button disabled={catalogLoading||catalogError} onClick={()=>open('reviews')}>{label('reviews')}</button>}
      <button disabled={!onlineReady} onClick={()=>open('ask')}>{label('ask')} ↗</button></footer>
    <dialog ref={dialog} data-panel={panel || undefined} aria-labelledby="lesson-dialog-title" onCancel={e => {if(busy)e.preventDefault();}}
      onClose={() => {setPanel('');setNotice('');setAuthEmail('');setFieldErrors({});}} onClick={e => {if(e.target === dialog.current && !busy && panel !== 'book') dialog.current.close();}}>
      <div className="lesson-panel"><header><h2 id="lesson-dialog-title" ref={heading} tabIndex={-1}>{authEmail ? t('clientAuth.bookingTitle') : panel === 'sent' ? t('lessonForm.sent')
        : panel && label(panel === 'book' || panel === 'ask' && askTime ? 'bookLesson' : panel)}</h2><button aria-label={label('close')} disabled={busy} onClick={() => dialog.current.close()}>×</button></header>
      {panel === 'level' && <><p>{label('levelText')}</p>
        <button type="button" className="lesson-primary" disabled={!onlineReady} onClick={() => book()}>{label('bookLesson')}</button></>}
      {panel === 'reviews' && (catalog.reviews.length ? catalog.reviews.map((v,i) => <blockquote key={i}>{v}</blockquote>) : <p>{label('emptyReviews')}</p>)}
      {panel === 'ask' && <form onSubmit={e => {e.preventDefault();const f=e.currentTarget;submit('feedback/',new FormData(f),() => {f.reset();setNotice('saved');});}}>
        {!session.email && <label>Email<input name="email" type="email" required /></label>}
        <label>{label('question')}<textarea name="text" maxLength="2000" required defaultValue={askTime ? pair + '\n' + askTime + '\n' : closed ? pair + '\n' : ''} /></label>
        {askTime && <small className="lesson-cancellation-note">{label('requestNote')}</small>}<button disabled={busy}>{label('send')}</button></form>}
      {panel === 'book' && <>
        {catalog.bookingPaused&&<p role="status">{t('clientAuth.bookingPaused')}</p>}
        <div hidden={!!authEmail}><LessonBooking key={draft} {...{source, target, choosePair, closed, busy, preferred}} languages={languageOptions}
          account={session} ready={onlineReady} csrf={session?.csrf || ''} locationEnabled={onlineReady && catalog.locationSearchVersion === 2 && !authEmail}
          locationStatus={onlineReady ? 'unavailable' : 'loading'} serverErrors={fieldErrors} clearServer={clearField} send={reserve} ask={() => open('ask')}/></div>
        {authEmail && authForm()}</>}
      {panel === 'sent' && <><p>{t('lessonForm.sentText')}</p>{routeFallback && <p role="status">{t('it.routeFallback')}</p>}
        <Link className="lesson-primary" to="/lessons/account" onClick={() => dialog.current.close()}>{t('cabinet.title')} →</Link></>}
      {notice && <p role={noticeDone?'status':'alert'} className={noticeDone?undefined:'dc-auth-alert'}>{notice.includes('.')?t(notice):label(notice)}</p>}</div>
    </dialog>
  </main>;
}
