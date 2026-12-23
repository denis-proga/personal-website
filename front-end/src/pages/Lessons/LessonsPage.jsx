import { Link } from 'react-router-dom';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import api from '../../api/client';
import resilientGet from '../../api/resilientGet';
import { getPublishedCatalogue, preferPublishedCatalogue } from '../../api/publishedCatalog.mjs';
import { readPublicCatalog, readPublicCatalogRecord, savePublicCatalog, clearPublicCatalog } from '../../api/publicCatalogCache.mjs';
import { isTransientReadError } from '../../api/retryRead.mjs';
import useReconnect from '../../hooks/useReconnect';
import SlotPicker from './SlotPicker';
import ClientAuth from '../../components/ClientAuth/ClientAuth';
import cards from './cards.webp';
import './lessons.css';

const codes = ['ru', 'uk', 'en', 'es', 'de'];
const get = (path, signal) => resilientGet('lessons/' + path, { signal }, data => {
  const valid = path === 'session/'
    ? typeof data?.csrf === 'string' && Array.isArray(data?.bookings)
    : Array.isArray(data?.directions) && Array.isArray(data?.slots) && Array.isArray(data?.reviews)
      && data.directions.every(d => Array.isArray(d.exercises));
  if (!valid) throw new Error('Invalid lessons response');
  return data;
});

function Trial({ direction, label, finish }) {
  const [index, setIndex] = useState(0);
  const [choice, setChoice] = useState('');
  const [words, setWords] = useState([]);
  const question = direction.exercises[index];
  function choose(answer, i) {
    if (question.kind !== 'phrase') return setChoice(answer);
    const sequence = [...words, i];
    setWords(sequence);
    if (sequence.length === question.choices.length) {
      setChoice(sequence.map(n => question.choices[n]).join(' '));
    }
  }
  const correct = choice === question.answer;
  function advance() {
    if (index + 1 === direction.exercises.length) return finish();
    setWords([]); setIndex(index + 1);
    setChoice('');
  }
  return <section className="lesson-trial" key={index}>
    <small>{index + 1} / {direction.exercises.length}</small><h2>{question.prompt}</h2>
    {question.image && <img className="lesson-question-image" src={question.image} alt="" />}
    <div className="lesson-answers">{question.choices.map((answer,i) =>
      <button key={i} aria-pressed={choice === answer || words.includes(i)} disabled={correct || words.includes(i)}
        onClick={() => choose(answer,i)}>{answer}</button>)}</div>
    {words.length > 0 && <p>{words.map(i => question.choices[i]).join(' ')} {!correct && <button onClick={() => {setWords([]);setChoice('');}}>{label('retry')}</button>}</p>}
    <p aria-live="polite">{correct ? label('right') + ' ' + question.explanation : choice && label('again')}</p>
    {correct && <div className="lesson-actions">
      {'speechSynthesis' in window && <button onClick={() => {
        const word = new SpeechSynthesisUtterance(question.answer);
        word.lang = direction.target;
        speechSynthesis.cancel(); speechSynthesis.speak(word);
      }}>{label('hear')}</button>}
      <button onClick={advance}>{label(index + 1 === direction.exercises.length ? 'finish' : 'next')}</button>
    </div>}
  </section>;
}

export default function LessonsPage() {
  const { t, i18n } = useTranslation();
  const label = key => t('lessons.' + key);
  const locale = i18n.resolvedLanguage || 'en';
  const names = new Intl.DisplayNames([locale], { type: 'language' });
  const date = value => new Intl.DateTimeFormat(locale, {dateStyle:'medium',timeStyle:'short',timeZone:'Europe/Madrid'}).format(new Date(value));
  const [catalog, setCatalog] = useState(null);
  const [session, setSession] = useState(null);
  const [cached, setCached] = useState(() => readPublicCatalog('lessons'));
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [sessionLoading, setSessionLoading] = useState(true);
  const [catalogError, setCatalogError] = useState(false);
  const [sessionError, setSessionError] = useState(false);
  const [sourceChoice, setSource] = useState('');
  const [targetChoice, setTarget] = useState('');
  const [panel, setPanel] = useState('');
  const [notice, setNotice] = useState('');
  const [acceptedRefresh, setAcceptedRefresh] = useState(false);
  const [busy, setBusy] = useState(false);
  const [authCooldown,setAuthCooldown]=useState(0);
  const [attempt, setAttempt] = useState(0);
  const [child, setChild] = useState(false);
  const [learner, setLearner] = useState('');
  const [slot, setSlot] = useState('');
  const [selected, setSelected] = useState(null);
  const dialog = useRef(null);
  const lock = useRef(false);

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
  const directions = (catalog || cached)?.directions || [];
  const sources = [...new Set(directions.map(d => d.source))];
  const source = sources.includes(sourceChoice) ? sourceChoice : sources.includes(locale) ? locale : sources[0];
  const options = directions.filter(d => d.source === source);
  const chosenDirection = options.find(d => d.target === targetChoice) || options[0];
  const direction = chosenDirection && {...chosenDirection, exercises:chosenDirection.exercises.filter(
    e => e.audience === 'all' || e.audience === (child ? 'child' : 'adult'))};
  function open(which, booking = null) {
    setNotice(''); setAcceptedRefresh(false); setSelected(booking); setPanel(which);
    if (!dialog.current.open) dialog.current.showModal();
  }
  async function submit(path, fields, success) {
    if (lock.current || !onlineReady) return;
    lock.current = true; setBusy(true); setNotice('');
    let accepted = false;
    try {
      const response = await api.post('lessons/' + path, new URLSearchParams(fields), {headers:{'X-CSRFToken':session.csrf}});
      accepted = true;
      if(path!=='login/'){const s = await get('session/'); setSession(s);}
      if (success) await success(response.data);
    } catch (e) {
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
      if(['bookingAuth','bookingDaily','bookingActive','bookingBlocked','bookingReview'].includes(protectionCode)){
        setNotice('clientAuth.'+protectionCode);return;
      }
      setNotice(path==='verify/'&&status===400?'clientAuth.invalidCode':(['login/','verify/'].includes(path)&&status===403)?'clientAuth.accessDenied':(({409:'conflict',429:'slow',503:'maildown'})[status] || 'fail'));
      if (status === 409) { setSlot(''); get('').then(setCatalog).catch(() => {}); }
    } finally { lock.current = false; setBusy(false); }
  }
  async function afterBooking() {
    setCatalog(await get('')); setSlot(''); open('account'); setNotice('saved');
  }
  function authForm() {
    return <ClientAuth post={(path,fields,success)=>submit(path.replace(/^lessons\//,''),fields,success)}
      busy={busy} cooldown={authCooldown} onVerified={()=>{}}/>;
  }

  return <main className="lessons-page">
    <header className="lesson-bar"><Link to="/?skipIntro=1"><img src="/avatar-brand.webp" alt="" />{t('header.name')}</Link>
      <nav><select aria-label="Language" value={locale} onChange={e => {setSource('');setTarget('');i18n.changeLanguage(e.target.value);}}>
        {codes.map(c => <option key={c} value={c}>{c.toUpperCase()}</option>)}</select>
        <button disabled={!onlineReady} onClick={() => open('account')}>{label('account')}</button></nav>
    </header>
    <div className="lesson-hero"><section><p className="lesson-kicker">{label('lead')}</p><h1>{label('title')}</h1>
      {direction?.intro && <p>{direction.intro}</p>}
      {direction && <div className="lesson-actions">{['self','child'].map((x,i) =>
        <button key={x} aria-pressed={child === Boolean(i)} onClick={() => setChild(Boolean(i))}>{label(x)}</button>)}</div>}
      {direction && <div className="lesson-selectors"><label>{label('source')}<select value={source} onChange={e => {setSource(e.target.value);setTarget('');}}>
        {sources.map(c => <option key={c} value={c}>{names.of(c)}</option>)}</select></label>
        <label>{label('target')}<select value={direction.target} onChange={e => setTarget(e.target.value)}>
          {options.map(d => <option key={d.id} value={d.target}>{names.of(d.target)}</option>)}</select></label></div>}
      <div className="lesson-actions">{!connectionError && !catalogLoading && direction?.exercises.length > 0 && <button onClick={() => open('try')}>{label('try')} →</button>}
      {direction && <button disabled={!onlineReady} onClick={() => open('book')}>{label('book')}</button>}</div>
      {acceptedRefresh && <p role="status">{t('connection.acceptedRefresh')}</p>}
      {!catalog && cached && <p role="status">{t('connection.cached')}</p>}
      {!onlineReady && <p role="status">{t(connectionError ? 'connection.unavailable' : 'connection.connecting')}
        {connectionError && <button onClick={() => setAttempt(n => n+1)}>{label('retry')}</button>}</p>}
      {catalog && !direction && <p role="status">{label('none')}</p>}
    </section><figure><img src={cards} alt="" /><figcaption key={direction?.id}>{direction && names.of(source) + ' → ' + names.of(direction.target)}</figcaption></figure></div>
    <footer>{['reviews','ask'].map(x => <button disabled={x === 'reviews' ? !catalog || catalogLoading || catalogError : !onlineReady} key={x} onClick={() => open(x)}>{label(x)} ↗</button>)}<Link to="/?skipIntro=1">{label('home')} ↗</Link></footer>
    <dialog ref={dialog} onClose={() => {setPanel('');setNotice('');}} onClick={e => {if(e.target === dialog.current && !busy) dialog.current.close();}}>
      <div className="lesson-panel"><header><h2>{panel && label(panel)}</h2><button aria-label={label('close')} onClick={() => dialog.current.close()}>×</button></header>
      {panel === 'try' && <Trial direction={direction} label={label} finish={() => onlineReady ? open('book') : dialog.current.close()} />}
      {panel === 'reviews' && (catalog.reviews.length ? catalog.reviews.map((v,i) => <blockquote key={i}>{v}</blockquote>) : <p>{label('emptyReviews')}</p>)}
      {panel === 'ask' && <form onSubmit={e => {e.preventDefault();const f=e.currentTarget;submit('feedback/',new FormData(f),() => {f.reset();setNotice('saved');});}}>
        {!session.email && <label>Email<input name="email" type="email" required /></label>}
        <label>{label('question')}<textarea name="text" maxLength="2000" required /></label><button disabled={busy}>{label('send')}</button></form>}
      {(panel === 'book' || panel === 'move') && <>
        {panel === 'book' && <><p>{names.of(source)} → {names.of(direction.target)}</p><div className="lesson-actions">{['self','child'].map((x,i) =>
          <button key={x} aria-pressed={child === Boolean(i)} onClick={() => setChild(Boolean(i))}>{label(x)}</button>)}</div>
          <label>{label('name')}<input list="lesson-learners" maxLength="80" value={learner} onChange={e => setLearner(e.target.value)} /></label><datalist id="lesson-learners">{[...new Set(session.bookings.map(b => b.learner))].map(n => <option key={n}>{n}</option>)}</datalist></>}
        <SlotPicker slots={catalog.slots} value={slot} onChange={setSlot} locale={locale} label={label} />
        {slot && (!session.email ? authForm() : <button disabled={busy || (panel==='book' && !learner.trim())}
          onClick={() => panel === 'book' ? submit('bookings/',{direction:direction.id,slot,learner,child},afterBooking)
            : submit('bookings/'+selected.id+'/',{action:'move',slot},afterBooking)}>{label('confirm')}</button>)}</>}
      {panel === 'account' && (!session.email ? authForm() : <>
        <p>{session.email}</p>
        {!session.bookings.length && <p>{label('emptyBookings')}</p>}
        {session.bookings.map(b => <article key={b.id}><strong>{date(b.start)} · Madrid</strong>
          <p>{b.learner} · {names.of(b.source)} → {names.of(b.target)}</p>{b.notes && <p>{b.notes}</p>}
          {b.cancelled ? <small>{label('cancelled')}</small> : new Date(b.start) > new Date() ? <div className="lesson-actions">
            <button onClick={() => {setSlot('');open('move',b);}}>{label('move')}</button>
            <button onClick={() => open('cancel',b)}>{label('cancel')}</button></div>
            : !b.reviewed && Date.now() >= Date.parse(b.start)+b.duration*60000 && <button onClick={() => open('review',b)}>{label('review')}</button>}</article>)}
        <label className="lesson-check"><input type="checkbox" checked={session.subscribed} disabled={busy}
          onChange={e => submit('subscription/',{enabled:e.target.checked})}/>{label('newsletter')}</label>
        <button disabled={busy} onClick={() => submit('logout/',{},() => dialog.current.close())}>{label('logout')}</button></>)}
      {panel==='cancel' && <><p>{selected.learner} · {date(selected.start)}</p><button disabled={busy} onClick={() => submit('bookings/'+selected.id+'/',{action:'cancel'},afterBooking)}>{label('cancel')}</button></>}
      {panel==='review' && <form onSubmit={e => {e.preventDefault();submit('bookings/'+selected.id+'/',{action:'review',text:new FormData(e.currentTarget).get('text')},afterBooking);}}>
        <textarea name="text" required aria-label={label('review')} maxLength="1500"/><button disabled={busy}>{label('send')}</button></form>}
      {notice && <p role={notice.startsWith('clientAuth.')?'alert':'status'} className={notice.startsWith('clientAuth.')?'dc-auth-alert':undefined}>{notice.startsWith('clientAuth.')?t(notice):label(notice)}</p>}</div>
    </dialog>
  </main>;
}
