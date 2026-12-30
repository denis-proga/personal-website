import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import resilientGet from '../../api/resilientGet';
import { dateFromDay, madridParts } from './calendar.mjs';
import { OPEN,CLOSE,LAST_WEEK,HALF_HOURS,plusDays,weekStart,minuteOfDay,clockLabel,percentage,pastUntil,validateWeek,stillSelectable,slotReason,emptySlices } from './weeklyCalendar.mjs';
import './weeklyCalendar.css';

const spanStyle=(start,end)=>({top:percentage(start)+'%',height:(percentage(end)-percentage(start))+'%'});

function BusyBlock({ range, label, until, inspect, touchesBefore, touchesAfter }) {
  const [start,end]=range;
  const length=end-start;
  // A past portion of a currently-running visit is dimmed without hiding
  // the remainder. The text always describes the entire interval.
  const past=Math.max(0,Math.min(1,(until-start)/length));
  const times=clockLabel(start)+'–'+clockLabel(end);
  const {className='',...inspection}=inspect||{};
  return <div className={'it-week-busy'+(length<75?' it-week-busy-short':'')+(length<30?' it-week-busy-tiny':'')+(touchesBefore?' touches-before':'')+(touchesAfter?' touches-after':'')+' '+className}
      style={spanStyle(start,end)} aria-label={label+', '+times} role={inspect?'button':'img'} {...inspection}>
    <div className="it-week-busy-text" aria-hidden="true">
      {length>=75&&<strong>{label}</strong>}<span>{times}</span>
    </div>
    {past>0&&<div className="it-week-busy-past" style={{height:past*100+'%'}} aria-hidden="true"/>}
  </div>;
}

function WeekPanel({ data, nowMs, chosen, onChoose, onSelect, interactive }) {
  const {t,i18n}=useTranslation();
  const locale=i18n.resolvedLanguage;
  const now=madridParts(new Date(nowMs));
  const currentMinute=minuteOfDay(now.time);
  const [tip,setTip]=useState(null);
  const anchor=useRef(null);
  const tipId=useId();
  function positionTip(current) {
    const rect=current.element.getBoundingClientRect();
    const x=current.source==='hover'?current.x:rect.left+rect.width/2;
    const y=current.source==='hover'?current.y:Math.max(8,rect.top);
    const margin=Math.min(145,window.innerWidth/2);
    const left=Math.max(margin,Math.min(window.innerWidth-margin,x));
    const below=y<48;
    setTip({id:current.id,message:current.message,left,top:below?y+18:y-9,below});
  }
  function closeTip() {anchor.current=null;setTip(null);}
  useEffect(()=>{
    if(!interactive){closeTip();return;}
    const close=()=>closeTip();
    const scroll=()=>{
      const current=anchor.current;
      if(!current)return;
      const rect=current.element.getBoundingClientRect();
      if(!current.element.isConnected||rect.bottom<=0||rect.top>=window.innerHeight
        ||current.source==='hover'&&!current.element.contains(document.elementFromPoint(current.x,current.y)))close();
      else positionTip(current);
    };
    const key=event=>{if(event.key==='Escape')close();};
    window.addEventListener('scroll',scroll,true);
    window.addEventListener('resize',close);
    window.addEventListener('keydown',key);
    // A touch tooltip stays until the next outside tap.
    const outside=event=>{if(!event.target.closest('.it-week-inspect'))close();};
    document.addEventListener('pointerdown',outside);
    return ()=>{
      window.removeEventListener('scroll',scroll,true);
      window.removeEventListener('resize',close);
      window.removeEventListener('keydown',key);
      document.removeEventListener('pointerdown',outside);
    };
  },[interactive,chosen,data]);
  function inspect(id,message,cls='') {
    function show(event,source) {
      anchor.current={element:event.currentTarget,id,message,source,x:event.clientX,y:event.clientY};
      positionTip(anchor.current);
    }
    const hide=()=>{if(anchor.current?.id===id)closeTip();};
    return {
      tabIndex:0,
      className:cls+(tip?.id===id?' is-inspected':''),
      'aria-describedby':tip?.id===id?tipId:undefined,
      onPointerEnter:event=>{if(event.pointerType!=='touch')show(event,'hover');},
      onPointerLeave:event=>{if(event.pointerType!=='touch')hide();},
      onFocus:event=>{if(event.currentTarget.matches(':focus-visible'))show(event,'focus');},
      onBlur:hide,
      onClick:event=>show(event,'click'),
      onKeyDown:event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();show(event,'focus');}},
    };
  }
  const dates=data.days.map(day=>day.date);
  const mobileDay=dates.includes(chosen)?chosen:dates.includes(now.day)?now.day:dates[0];
  const dateLabel=new Intl.DateTimeFormat(locale,{weekday:'long',day:'numeric',month:'long',year:'numeric',timeZone:'UTC'});
  const weekday=new Intl.DateTimeFormat(locale,{weekday:'long',timeZone:'UTC'});
  const shortDay=new Intl.DateTimeFormat(locale,{weekday:'short',timeZone:'UTC'});
  const busyLabel=t('it.schedule.busy');
  return <>
    <div className="it-week-day-picker" aria-label={t('it.schedule.days')} role="group">
      {dates.map(day=><button type="button" key={day} aria-label={dateLabel.format(dateFromDay(day))}
        aria-pressed={day===mobileDay} aria-current={day===now.day?'date':undefined}
        className={day<now.day?'is-past':''} disabled={!interactive} onClick={()=>onChoose?.(day)}>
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
      {data.days.map(({date,busy,starts})=>{
        const until=pastUntil(date,now);
        const isToday=date===now.day;
        const fullDate=dateLabel.format(dateFromDay(date));
        return <div key={date} className={'it-week-day'+(date===mobileDay?' is-mobile-day':'')+(isToday?' is-today':'')+(date<now.day?' is-past':'')}
          role="group" aria-label={fullDate}>
          <div className="it-week-day-head">
            <span>{weekday.format(dateFromDay(date))}</span><strong>{Number(date.slice(-2))}</strong>
          </div>
          <div className="it-week-track">
            {until>OPEN&&<div className="it-week-past" style={spanStyle(OPEN,until)} aria-hidden="true"/>}
            {busy.map((range,index)=><BusyBlock key={range[0]} range={range} label={busyLabel} until={until}
              touchesBefore={busy[index-1]?.[1]===range[0]} touchesAfter={busy[index+1]?.[0]===range[1]}
              inspect={interactive?inspect(date+'-busy-'+range[0],busyLabel+' · '+clockLabel(range[0])+'–'+clockLabel(range[1]),'it-week-inspect'):undefined}/>)}
            {interactive&&HALF_HOURS.slice(0,-1).flatMap(start=>{
              const time=clockLabel(start),end=clockLabel(start+60);
              const reason=slotReason(date,start,nowMs,starts,data.bookingPaused);
              if(reason==='free')return <button key={start} type="button" className="it-week-slot" style={spanStyle(start,start+30)}
                data-date={date} data-start={time}
                aria-label={t('it.schedule.selectSlot',{date:fullDate,start:time,end})}
                onClick={()=>{closeTip();onSelect?.(date,start);}}>
                <span aria-hidden="true">{time}–{end}</span>
              </button>;
              const message=t('it.schedule.reason.'+reason);
              return emptySlices(start,start+30,busy).map(([from,to])=><button key={from} type="button"
                style={spanStyle(from,to)} data-date={date} data-start={time} data-reason={reason}
                aria-label={fullDate+', '+clockLabel(from)+'–'+clockLabel(to)+': '+message}
                {...inspect(date+'-empty-'+from,message,'it-week-info it-week-inspect')}/>);
            })}
            {isToday&&currentMinute>=OPEN&&currentMinute<CLOSE&&<div className="it-week-now" style={{top:percentage(currentMinute)+'%'}} aria-hidden="true">
              <span>{now.time}</span>
            </div>}
          </div>
        </div>;
      })}
    </div>
    {interactive&&tip&&createPortal(<div id={tipId} className={'it-week-tip'+(tip.below?' is-below':'')}
      style={{left:tip.left,top:tip.top}} role="tooltip">{tip.message}</div>,document.body)}
  </>;
}

const serverClock=(entry,clock)=>Date.parse(entry.data.now)+Math.max(0,clock-entry.received);
function fresh(entry, revision, clock) {
  return entry && entry.revision===revision && clock-entry.received<=120000
    && entry.data.weekStart===weekStart(madridParts(new Date(serverClock(entry,clock))).day,entry.offset);
}

export default function WeeklyCalendar({ enabled, revision, connectionError, reconnect, onSelect, hint }) {
  const {t,i18n}=useTranslation();
  const locale=i18n.resolvedLanguage;
  const [offset,setOffset]=useState(0); // requested week, not the displayed week
  const [chosen,setChosen]=useState('');
  const [response,setResponse]=useState(null);
  const [transition,setTransition]=useState(null);
  const [error,setError]=useState(null);
  const [loading,setLoading]=useState(false);
  const [reload,setReload]=useState(0);
  const [clock,setClock]=useState(()=>performance.now());
  const section=useRef(null);
  const latest=useRef(null);
  const chosenRef=useRef('');
  const request=useRef(false);
  const lastFetch=useRef(-Infinity);
  const inView=useRef(false);
  const current=enabled&&fresh(response,revision,clock)?response:null;
  // Retain the current, correctly labelled week while a different one loads.
  const shownOffset=current?.offset??offset;
  const nowMs=current?serverClock(current,clock):Date.now();
  const now=madridParts(new Date(nowMs));
  const first=current?.data.weekStart||weekStart(now.day,shownOffset);
  const dates=Array.from({length:7},(_,i)=>plusDays(first,i));
  const rangeFormat=new Intl.DateTimeFormat(locale,{day:'numeric',month:'long',year:'numeric',timeZone:'UTC'});
  const rangeLabel=rangeFormat.formatRange
    ?rangeFormat.formatRange(dateFromDay(dates[0]),dateFromDay(dates[6]))
    :rangeFormat.format(dateFromDay(dates[0]))+' – '+rangeFormat.format(dateFromDay(dates[6]));
  const failed=error!==null||(!enabled&&connectionError);
  const navigating=loading&&offset!==shownOffset;
  const locked=Boolean(navigating||transition);
  const interactive=Boolean(current&&onSelect&&!failed&&!loading&&!transition);

  useEffect(()=>{
    const timer=setInterval(()=>setClock(performance.now()),1000);
    return ()=>clearInterval(timer);
  },[]);
  useEffect(()=>{
    if(!enabled)return;
    const controller=new AbortController();
    request.current=true;
    lastFetch.current=performance.now();
    setLoading(true);setError(null);
    resilientGet('it/schedule/',{signal:controller.signal,params:{week:offset}},value=>validateWeek(value,offset))
      .then(data=>{
        if(controller.signal.aborted)return;
        const received=performance.now(), previous=latest.current;
        const next={offset,revision,data,received};
        const changed=previous&&previous.offset!==offset&&fresh(previous,revision,received);
        if(changed){
          if(!window.matchMedia('(prefers-reduced-motion: reduce)').matches)
            setTransition({outgoing:previous,direction:offset>previous.offset?'next':'previous',chosen:chosenRef.current});
          setChosen('');chosenRef.current='';
        }
        latest.current=next;
        setResponse(next);setClock(received);
      }).catch(()=>{
        if(!controller.signal.aborted){
          // A failed navigation never erases a still-fresh displayed week.
          // It is clearly marked and cannot be booked until a fresh read.
          setError(offset);
        }
      }).finally(()=>{
        if(!controller.signal.aborted){request.current=false;setLoading(false);lastFetch.current=performance.now();}
      });
    return ()=>{controller.abort();request.current=false;};
  },[enabled,offset,revision,reload]);
  useEffect(()=>{
    if(!transition)return;
    // Also finish if animationend is suppressed by reduced motion or a hidden tab.
    const timer=setTimeout(()=>setTransition(null),450);
    return ()=>clearTimeout(timer);
  },[transition]);
  useEffect(()=>{
    if(!enabled)return;
    const refresh=()=>{
      if(inView.current && !document.hidden && !request.current && performance.now()-lastFetch.current>=60000)
        setReload(v=>v+1);
    };
    const observer=typeof IntersectionObserver==='function'?new IntersectionObserver(entries=>{
      inView.current=entries[0]?.isIntersecting||false;refresh();
    }):null;
    if(observer&&section.current)observer.observe(section.current);
    if(!observer)inView.current=true;
    const timer=setInterval(refresh,15000);
    window.addEventListener('focus',refresh);
    document.addEventListener('visibilitychange',refresh);
    return ()=>{observer?.disconnect();clearInterval(timer);window.removeEventListener('focus',refresh);document.removeEventListener('visibilitychange',refresh);};
  },[enabled]);
  // Roll into the new Barcelona week; never animate into historical data.
  const weekExpired=response&&response.data.weekStart!==weekStart(madridParts(new Date(serverClock(response,clock))).day,response.offset);
  useEffect(()=>{
    if(enabled&&weekExpired&&!request.current){
      setChosen('');chosenRef.current='';setTransition(null);setReload(v=>v+1);
    }
  },[enabled,weekExpired]);
  if(enabled===false)return null;

  function navigate(delta) {
    if(locked)return;
    const next=Math.max(0,Math.min(LAST_WEEK,shownOffset+delta));
    if(next===shownOffset)return;
    if(next===offset)setReload(v=>v+1);
    setOffset(next);setLoading(true);setError(null);
  }
  function chooseDay(day){setChosen(day);chosenRef.current=day;}
  function select(date,start){
    if(!interactive || !fresh(current,revision,performance.now()))return;
    if(!current.data.days.find(day=>day.date===date)?.starts.includes(start))return;
    if(!stillSelectable(date,start,serverClock(current,performance.now()))){setReload(v=>v+1);return;}
    onSelect(date+' '+clockLabel(start));
  }
  return <section className="it-section it-week-section" ref={section} aria-labelledby="it-week-heading">
    <header className="it-week-toolbar">
      <div className="it-week-title"><h2 id="it-week-heading">{t('it.schedule.title')}</h2>
        <span className="it-week-zone"><i aria-hidden="true"/>{t('it.barcelonaTime')}</span></div>
      <div className="it-week-navigation">
        <div className="it-week-range" aria-live="polite">
          <strong>{rangeLabel}</strong>
          <small>{shownOffset===0?t('it.schedule.current'):t('it.schedule.ahead',{count:shownOffset})}</small>
        </div>
        <div className="it-week-arrows">
          <button type="button" aria-label={t('it.schedule.previous')} disabled={shownOffset===0||locked} onClick={()=>navigate(-1)}>{navigating&&offset<shownOffset?'…':'‹'}</button>
          <button type="button" aria-label={t('it.schedule.next')} disabled={shownOffset===LAST_WEEK||locked} onClick={()=>navigate(1)}>{navigating&&offset>shownOffset?'…':'›'}</button>
        </div>
      </div>
    </header>
    {!current?<div className="it-week-status" role="status">
      <span>{t(failed?'it.schedule.unavailable':'it.schedule.loading')}</span>
      {failed&&<button type="button" onClick={()=>enabled?setReload(v=>v+1):reconnect()}>{t('lessons.retry')}</button>}
    </div>:<>
      <div className={'it-week-stage'+(transition?' is-sliding '+transition.direction:'')} aria-busy={loading}>
        {transition&&<div className="it-week-slide-layer it-week-slide-outgoing" aria-hidden="true">
          <WeekPanel data={transition.outgoing.data} nowMs={serverClock(transition.outgoing,clock)}
            chosen={transition.chosen} interactive={false}/>
        </div>}
        <div className="it-week-slide-layer it-week-slide-current" data-week={current.offset} key={current.data.weekStart}
          onAnimationEnd={event=>{if(event.target===event.currentTarget)setTransition(null);}}>
          <WeekPanel data={current.data} nowMs={nowMs} chosen={chosen} onChoose={chooseDay}
            interactive={interactive} onSelect={select}/>
        </div>
      </div>
      {failed&&<div className="it-week-inline-status" role="status">
        <span>{t('it.schedule.unavailable')}</span>
        <button type="button" onClick={()=>{setLoading(true);setReload(v=>v+1);}}>{t('lessons.retry')}</button>
      </div>}
      <div className="it-week-footer">
        <div className="it-week-legend">
          {['free','busy','past'].map(state=><span key={state}><i className={'it-week-key-'+state}/>{t('it.schedule.'+state)}</span>)}
        </div>
        <small>{t(current.data.bookingPaused?'clientAuth.bookingPaused':current.data.days.some(day=>day.starts.length)?hint||'it.schedule.selectNote':'it.schedule.note')}</small>
      </div>
    </>}
  </section>;
}
