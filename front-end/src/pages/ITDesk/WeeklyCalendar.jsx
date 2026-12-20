import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import resilientGet from '../../api/resilientGet';
import { dateFromDay, madridParts } from './calendar.mjs';
import { OPEN,CLOSE,LAST_WEEK,HALF_HOURS,plusDays,weekStart,minuteOfDay,clockLabel,percentage,pastUntil,validateWeek } from './weeklyCalendar.mjs';
import './weeklyCalendar.css';

const spanStyle=(start,end)=>({top:percentage(start)+'%',height:(percentage(end)-percentage(start))+'%'});

function BusyBlock({ range, label, until }) {
  const [start,end]=range;
  const length=end-start;
  // A past portion of a currently-running visit is dimmed without hiding
  // the remainder. The text always describes the entire interval.
  const past=Math.max(0,Math.min(1,(until-start)/length));
  const times=clockLabel(start)+'–'+clockLabel(end);
  return <div className={'it-week-busy'+(length<75?' it-week-busy-short':'')+(length<30?' it-week-busy-tiny':'')}
      style={spanStyle(start,end)} aria-label={label+', '+times} role="img" title={label+' · '+times}>
    <div className="it-week-busy-text" aria-hidden="true">
      {length>=75&&<strong>{label}</strong>}<span>{times}</span>
    </div>
    {past>0&&<div className="it-week-busy-past" style={{height:past*100+'%'}} aria-hidden="true"/>}
  </div>;
}

export default function WeeklyCalendar({ enabled, revision, connectionError, reconnect }) {
  const {t,i18n}=useTranslation();
  const locale=i18n.resolvedLanguage;
  const [offset,setOffset]=useState(0);
  const [chosen,setChosen]=useState('');
  const [response,setResponse]=useState(null);
  const [error,setError]=useState(null);
  const [reload,setReload]=useState(0);
  const [clock,setClock]=useState(()=>performance.now());
  const section=useRef(null);
  const request=useRef(false);
  const lastFetch=useRef(-Infinity);
  const inView=useRef(false);
  const live=response?.offset===offset&&response.revision===revision?response:null;
  const now=live?madridParts(new Date(Date.parse(live.data.now)+Math.max(0,clock-live.received))):madridParts();
  const first=weekStart(now.day,offset);
  const data=enabled&&live?.data.weekStart===first&&error!==offset&&clock-live.received<=120000?live.data:null;
  const dates=Array.from({length:7},(_,i)=>plusDays(data?.weekStart||first,i));
  const mobileDay=dates.includes(chosen)?chosen:dates.includes(now.day)?now.day:dates[0];
  const dateLabel=new Intl.DateTimeFormat(locale,{weekday:'long',day:'numeric',month:'long',year:'numeric',timeZone:'UTC'});
  const weekday=new Intl.DateTimeFormat(locale,{weekday:'long',timeZone:'UTC'});
  const shortDay=new Intl.DateTimeFormat(locale,{weekday:'short',timeZone:'UTC'});
  const rangeFormat=new Intl.DateTimeFormat(locale,{day:'numeric',month:'long',year:'numeric',timeZone:'UTC'});
  const rangeLabel=rangeFormat.formatRange
    ?rangeFormat.formatRange(dateFromDay(dates[0]),dateFromDay(dates[6]))
    :rangeFormat.format(dateFromDay(dates[0]))+' – '+rangeFormat.format(dateFromDay(dates[6]));
  const busyLabel=t('it.schedule.busy');
  useEffect(()=>{
    const timer=setInterval(()=>setClock(performance.now()),15000);
    return ()=>clearInterval(timer);
  },[]);
  useEffect(()=>{
    if(!enabled)return;
    const controller=new AbortController();
    request.current=true;
    lastFetch.current=performance.now();
    setError(null);
    resilientGet('it/schedule/',{signal:controller.signal,params:{week:offset}},value=>validateWeek(value,offset))
      .then(data=>{
        if(controller.signal.aborted)return;
        const received=performance.now();
        setResponse({offset,revision,data,received});
        setClock(received);
      }).catch(()=>{
        if(!controller.signal.aborted){setResponse(null);setError(offset);}
      }).finally(()=>{if(!controller.signal.aborted){request.current=false;lastFetch.current=performance.now();}});
    return ()=>{controller.abort();request.current=false;};
  },[enabled,offset,revision,reload]);
  useEffect(()=>{
    if(!enabled)return;
    const refresh=()=>{
      if(inView.current && !document.hidden && !request.current && performance.now()-lastFetch.current>=60000)
        setReload(v=>v+1);
    };
    const observer=typeof IntersectionObserver==='function'?new IntersectionObserver(entries=>{
      inView.current=entries[0]?.isIntersecting||false;
      refresh();
    }):null;
    if(observer&&section.current)observer.observe(section.current);
    if(!observer)inView.current=true;
    const timer=setInterval(refresh,15000);
    window.addEventListener('focus',refresh);
    document.addEventListener('visibilitychange',refresh);
    return ()=>{observer?.disconnect();clearInterval(timer);window.removeEventListener('focus',refresh);document.removeEventListener('visibilitychange',refresh);};
  },[enabled]);
  // Roll into the new week without exposing a past week or mislabelling
  // intervals. Offset remains relative to the current Barcelona week.
  useEffect(()=>{
    if(enabled&&live&&live.data.weekStart!==first&&!request.current){
      setChosen('');setReload(v=>v+1);
    }
  },[enabled,first,live]);
  if(enabled===false)return null;
  const currentMinute=minuteOfDay(now.time);
  const failed=error===offset||(!enabled&&connectionError);
  function navigate(delta) {
    setOffset(v=>Math.max(0,Math.min(LAST_WEEK,v+delta)));
    setChosen('');
    // Do not display a week's old response when returning to it.
    setResponse(null);setError(null);
  }
  return <section className="it-section it-week-section" ref={section} aria-labelledby="it-week-heading">
    <header className="it-week-toolbar">
      <div className="it-week-title"><h2 id="it-week-heading">{t('it.schedule.title')}</h2>
        <span className="it-week-zone"><i aria-hidden="true"/>{t('it.barcelonaTime')}</span></div>
      <div className="it-week-navigation">
        <div className="it-week-range" aria-live="polite">
          <strong>{rangeLabel}</strong>
          <small>{offset===0?t('it.schedule.current'):t('it.schedule.ahead',{count:offset})}</small>
        </div>
        <div className="it-week-arrows">
          <button type="button" aria-label={t('it.schedule.previous')} disabled={offset===0} onClick={()=>navigate(-1)}>‹</button>
          <button type="button" aria-label={t('it.schedule.next')} disabled={offset===LAST_WEEK} onClick={()=>navigate(1)}>›</button>
        </div>
      </div>
    </header>
    {!data?<div className="it-week-status" role="status">
      <span>{t(failed?'it.schedule.unavailable':'it.schedule.loading')}</span>
      {failed&&<button type="button" onClick={()=>enabled?setReload(v=>v+1):reconnect()}>{t('lessons.retry')}</button>}
    </div>:<>
      <div className="it-week-day-picker" aria-label={t('it.schedule.days')} role="group">
        {dates.map(day=><button type="button" key={day} aria-label={dateLabel.format(dateFromDay(day))}
          aria-pressed={day===mobileDay} aria-current={day===now.day?'date':undefined} className={day<now.day?'is-past':''} onClick={()=>setChosen(day)}>
          <span>{shortDay.format(dateFromDay(day))}</span><strong>{Number(day.slice(-2))}</strong>
        </button>)}
      </div>
      <div className="it-week-grid">
        <div className="it-week-axis">
          <div className="it-week-axis-head" aria-hidden="true"/>
          <div className="it-week-axis-times" aria-hidden="true">
            {HALF_HOURS.filter(m=>m%60===0).map(m=><span key={m} style={{top:percentage(m)+'%'}}>{clockLabel(m)}</span>)}
          </div>
        </div>
        {data.days.map(({date,busy})=>{
          const until=pastUntil(date,now);
          const isToday=date===now.day;
          return <div key={date} className={'it-week-day'+(date===mobileDay?' is-mobile-day':'')+(isToday?' is-today':'')+(date<now.day?' is-past':'')}
            role="group" aria-label={dateLabel.format(dateFromDay(date))}>
            <div className="it-week-day-head">
              <span>{weekday.format(dateFromDay(date))}</span><strong>{Number(date.slice(-2))}</strong>
            </div>
            <div className="it-week-track">
              {until>OPEN&&<div className="it-week-past" style={spanStyle(OPEN,until)} aria-hidden="true"/>}
              {busy.map(range=><BusyBlock key={range[0]} range={range} label={busyLabel} until={until}/>)}
              {isToday&&currentMinute>=OPEN&&currentMinute<CLOSE&&<div className="it-week-now" style={{top:percentage(currentMinute)+'%'}} aria-hidden="true">
                <span>{now.time}</span>
              </div>}
            </div>
          </div>;
        })}
      </div>
      <div className="it-week-footer">
        <div className="it-week-legend">
          {['free','busy','past'].map(state=><span key={state}><i className={'it-week-key-'+state}/>{t('it.schedule.'+state)}</span>)}
        </div>
        <small>{t('it.schedule.note')}</small>
      </div>
    </>}
  </section>;
}
