import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { madridParts, dateFromDay, dayKey, monthKey, shiftMonth, monthCells, validPreference } from './calendar.mjs';

import resilientGet from '../../api/resilientGet';
import { clockLabel } from './weeklyCalendar.mjs';
import DayHours from './DayHours';

const pad = n => String(n).padStart(2,'0');
const rowHeight = 38;

function TimeWheel({ label, value, max, options, onChange }) {
  const values = options || Array.from({length:max+1},(_,n)=>n);
  const index = Math.max(0,values.indexOf(value));
  const last = values.length-1;
  const wheel = useRef(null);
  // Only react to an actual external change, not the intermediate native scroll.
  useLayoutEffect(() => {
    const el = wheel.current;
    if (el && Math.round(el.scrollTop / rowHeight) !== index) el.scrollTop = index * rowHeight;
  }, [index,values.join(',')]);
  function select(index) {
    const next = Math.max(0, Math.min(last,index));
    wheel.current.scrollTop = next * rowHeight;
    onChange(values[next]);
  }
  return <div className="it-wheel-frame">
    <span className="it-wheel-label">{label}</span>
    <div className="it-wheel-mask">
      <div className="it-wheel-line" aria-hidden="true"/>
      <div ref={wheel} className="it-time-wheel" role="spinbutton" tabIndex={0}
        aria-label={label} aria-valuemin={values[0]} aria-valuemax={values[last]} aria-valuenow={value} aria-valuetext={pad(value)}
        onScroll={e => {
          const index = Math.max(0,Math.min(last,Math.round(e.currentTarget.scrollTop/rowHeight)));
          if (values[index]!==value) onChange(values[index]);
        }}
        onKeyDown={e => {
          const increment = {ArrowUp:1,ArrowDown:-1,PageUp:5,PageDown:-5}[e.key];
          if (increment !== undefined || e.key==='Home' || e.key==='End') {
            e.preventDefault();
            select(e.key==='Home'?0:e.key==='End'?last:index+increment);
          }
        }}>
        {values.map((n,i) => <div key={n} aria-hidden="true"
          className={n===value?'is-selected':''} onClick={()=>select(i)}>{pad(n)}</div>)}
      </div>
    </div>
  </div>;
}

export default function PreferredTime({ slots, value, onChange, required=false, error }) {
  const { t,i18n } = useTranslation();
  const locale = i18n.resolvedLanguage;
  const now = madridParts();
  const tomorrow = new Date(Date.parse(now.day+'T12:00:00Z')+86400000);
  const selectedDay = value.split(' ')[0] || '';
  const fallbackDay = dayKey(tomorrow);
  const selectedTime = value.split(' ')[1] || '10:00';
  const [hour,minute] = selectedTime.split(':').map(Number);
  const [open,setOpen] = useState(false);
  const [attempted,setAttempted] = useState(false);
  const [month,setMonth] = useState(monthKey(selectedDay||now.day));
  const bodyId = useId();
  const calendarLabel = useId();
  const errorId = useId();
  const zoneId = useId();
  const displayDate = useMemo(()=>new Intl.DateTimeFormat(locale,{day:'numeric',month:'long',year:'numeric',timeZone:'UTC'}),[locale]);
  const monthLabel = useMemo(()=>new Intl.DateTimeFormat(locale,{month:'long',year:'numeric',timeZone:'UTC'}),[locale]);
  const weekday = useMemo(()=>new Intl.DateTimeFormat(locale,{weekday:'short',timeZone:'UTC'}),[locale]);
  const selectedLabel = value ? `${displayDate.format(dateFromDay(selectedDay))} · ${selectedTime}` : t('it.chooseDateTime');
  const suggestions = useMemo(()=>(slots||[]).flatMap(slot => {
    const date = new Date(slot);
    if (!Number.isFinite(date.getTime()) || date<=new Date()) return [];
    const p = madridParts(date);
    return [{day:p.day,time:p.time}];
  }),[slots]);
  const daysWithSlots = new Set(suggestions.map(s=>s.day));
  const currentSuggestions = suggestions.filter(s=>s.day===selectedDay && (s.day+' '+s.time)>(now.day+' '+now.time));
  const invalid = !!value && !validPreference(value);
  const dateError=error || (invalid?'futureTime':required&&attempted&&!value?'chooseTime':null);
  function chooseDay(day) {
    let time = suggestions.find(s=>s.day===day)?.time || selectedTime;
    if (day===now.day && time<=now.time) {
      // The next actual minute (Madrid), including the midnight/day boundary.
      const next = madridParts(new Date(Date.now()+60000));
      if (next.day!==day) return;
      time = next.time;
    }
    onChange(day+' '+time);
  }
  function changeTime(h,m) {
    const day = selectedDay || fallbackDay;
    if (!selectedDay) setMonth(monthKey(day));
    onChange(day+' '+pad(h)+':'+pad(m));
  }
  return <div className="it-preference">
    <span id={calendarLabel} className="it-field-label">{t(required?'it.appointment':'it.preferred')}</span>
    <input type="hidden" name="preferred" value={value}/>
    <div className="it-date-summary">
      <button type="button" className="it-date-toggle" aria-expanded={open} aria-controls={bodyId} aria-invalid={dateError?true:undefined}
        aria-describedby={[required?zoneId:null,dateError?errorId:null].filter(Boolean).join(' ')||undefined}
        onClick={()=>setOpen(v=>!v)}>
        <span className="it-calendar-icon" aria-hidden="true"><i/></span>
        <span>{selectedLabel}</span><span aria-hidden="true">{open?'⌃':'⌄'}</span>
      </button>
      {value && <button className="it-date-clear" type="button" onClick={()=>onChange('')} aria-label={t('it.clearDate')}>×</button>}
    </div>
    {open && <div id={bodyId} className="it-calendar-panel" role="group" aria-labelledby={calendarLabel}>
      <div className="it-calendar-layout">
        <div className="it-calendar">
          <div className="it-month-bar">
            <button type="button" aria-label={t('it.previousMonth')} disabled={month<=monthKey(now.day)}
              onClick={()=>setMonth(m=>shiftMonth(m,-1))}>‹</button>
            <strong aria-live="polite">{monthLabel.format(dateFromDay(month+'-01'))}</strong>
            <button type="button" aria-label={t('it.nextMonth')} onClick={()=>setMonth(m=>shiftMonth(m,1))}>›</button>
          </div>
          <div className="it-days">
            {Array.from({length:7},(_,i)=><span className="it-weekday" key={'weekday'+i}>{weekday.format(new Date(Date.UTC(2024,0,1+i,12)))}</span>)}
            {monthCells(month).map((day,i)=>day
              ? <button type="button" key={day} disabled={day<now.day}
                  className={day===now.day?'it-today':''}
                  aria-label={displayDate.format(dateFromDay(day))} aria-pressed={day===selectedDay}
                  data-suggested={daysWithSlots.has(day)?'true':undefined}
                  onClick={()=>chooseDay(day)}>{Number(day.slice(-2))}</button>
              : <span aria-hidden="true" key={'empty'+i}/>)}
          </div>
        </div>
        <div className="it-time-panel">
          <p>{t('it.preferredTime')}</p>
          <div className="it-wheels">
            <TimeWheel label={t('it.hours')} value={hour} max={23} onChange={h=>changeTime(h,minute)}/>
            <span className="it-time-colon" aria-hidden="true">:</span>
            <TimeWheel label={t('it.minutes')} value={minute} max={59} onChange={m=>changeTime(hour,m)}/>
          </div>
          {!required&&<small>{t('it.timeZone')}</small>}
        </div>
      </div>
      {currentSuggestions.length>0 && <div className="it-suggested-times"><small>{t('it.suggestedTimes')}</small>
        {currentSuggestions.map(s=><button type="button" key={s.day+s.time} onClick={()=>onChange(s.day+' '+s.time)}
          aria-pressed={selectedTime===s.time}>{s.time}</button>)}</div>}
      <button type="button" className="it-calendar-done" onClick={()=>{setAttempted(true);if(!required||(value&&!invalid))setOpen(false);}}>{t('it.applyDate')}</button>
    </div>}
    {required&&<small className="it-time-zone" id={zoneId}>{t('it.barcelonaTime')}</small>}
    {dateError && <small id={errorId} className="it-input-error" role="alert">{t('it.validation.'+dateError)}</small>}
  </div>;
}

// Server-issued start times, never cached or synthesized by the browser.
// `lesson` = {minutes} switches to the lessons calendar with its own length:
// there a day opens the list of its free hours instead of the wheels.
export function BookingTime({ mode, method, lesson, ready, value, onChange, error, busy, formatRevision, validationKey, reportValidity, routingEnabled, routingProvider }) {
  const {t,i18n}=useTranslation();
  const locale=i18n.resolvedLanguage;
  const [open,setOpen]=useState(false),[month,setMonth]=useState(monthKey(value||madridParts().day));
  const [result,setResult]=useState(null),[retry,setRetry]=useState(0);
  const bodyId=useId(),errorId=useId();
  const toggle=useRef(null),hoursBox=useRef(null);
  const [viewed,setViewed]=useState('');
  const day=value.slice(0,10),time=value.slice(11);
  const selectedMonth=day?monthKey(day):'';
  const length=lesson?.minutes;
  const configKey=[mode,method,length,formatRevision,retry].join('/');
  const wanted=[...new Set([open?month:'',selectedMonth].filter(Boolean))].sort().join(',');
  const records=ready&&result?.key===configKey?result.months:{};
  const live=records[month]?.data||null;
  const failed=records[month]?.failed;
  const checked=records[selectedMonth]?.data||null;
  const checkFailed=records[selectedMonth]?.failed;
  useEffect(()=>{
    // A selected date is checked even when the picker is collapsed.
    // Browse another month without losing the selected month's validation.
    if(!ready||!wanted)return;
    const controller=new AbortController();
    const requested=wanted.split(',');
    setResult(previous=>({key:configKey,months:previous?.key===configKey
      ?Object.fromEntries(Object.entries(previous.months).filter(([m])=>requested.includes(m))):{}}));
    function record(m,entry){
      if(!controller.signal.aborted)setResult(previous=>({key:configKey,months:{
        ...(previous?.key===configKey?previous.months:{}),[m]:entry}}));
    }
    for(const m of requested){
      resilientGet(length?'lessons/availability/':'it/availability/',{signal:controller.signal,
        params:length?{month:m,place:method,duration:length}:{month:m,mode,consultation_mode:method}},data=>{
        if(!data?.days || !(length?[length]:[60,120]).includes(data.duration) || typeof data.today!=='string'
          ||Object.entries(data.days).some(([d,times])=>!d.startsWith(m)||!Array.isArray(times)
          ||times.some(time=>!/^([01]\d|2[0-3]):(00|15|30|45)$/.test(time))))
          throw new Error('Invalid availability');
        return data;
      }).then(data=>record(m,{data})).catch(()=>record(m,{failed:true}));
    }
    return ()=>controller.abort();
  },[ready,configKey,wanted,mode,method]);
  useEffect(()=>{if(error==='timeUnavailable'){setOpen(true);setMonth(monthKey(value||madridParts().day));setRetry(r=>r+1);}},[error]);
  const confirmed=!!(value&&checked?.days?.[day]?.includes(time)&&!error);
  useEffect(()=>{reportValidity?.({key:validationKey,valid:confirmed});},[reportValidity,validationKey,confirmed]);
  const today=live?.today || madridParts().day;
  const dates=new Intl.DateTimeFormat(locale,{day:'numeric',month:'long',year:'numeric',timeZone:'UTC'});
  const months=new Intl.DateTimeFormat(locale,{month:'long',year:'numeric',timeZone:'UTC'});
  const weekdays=new Intl.DateTimeFormat(locale,{weekday:'short',timeZone:'UTC'});
  const starts=live?.days?.[day] || [];
  const hours=[...new Set(starts.map(s=>Number(s.slice(0,2))))];
  const hour=Number(time.slice(0,2));
  const minute=Number(time.slice(3));
  const minutes=starts.filter(s=>Number(s.slice(0,2))===hour).map(s=>Number(s.slice(3)));
  const selected=starts.includes(time);
  const duration=length||(mode==='advice'?60:120);
  const endMinute=value?hour*60+minute+duration:null;
  const end=endMinute!==null?clockLabel(endMinute):'';
  const unavailable=!!(value&&checked&&!checked.days[day]?.includes(time));
  const issue=error || (unavailable?'timeUnavailable':null);
  const checking=!!value&&!checked&&!checkFailed&&!issue;
  const alternatives=unavailable?Object.entries(checked.days).sort(([a],[b])=>a.localeCompare(b))
    .flatMap(([d,times])=>times.map(t=>d+' '+t)):[];
  const nearest=[...alternatives.filter(v=>v>value),...alternatives.filter(v=>v<value).reverse()].slice(0,3);
  const shownDay=lesson?viewed||day:day;
  function chooseDay(d){if(lesson)setViewed(d);else onChange(d+' '+live.days[d][0]);}
  function chooseOther(){setMonth(monthKey(day||today));setOpen(true);if(checkFailed)setRetry(r=>r+1);}
  function chooseHour(hour){onChange(shownDay+' '+hour);setViewed('');setOpen(false);toggle.current?.focus();}
  useEffect(()=>{
    // On a phone the hours open under the calendar, outside the screen.
    if(viewed)hoursBox.current?.scrollIntoView({block:'nearest',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
  },[viewed]);

  return <div className="it-preference">
    <span className="it-field-label">{t('it.appointment')}</span>
    <input type="hidden" name="preferred" value={value}/>
    <div className="it-date-summary">
      <button type="button" ref={toggle} className="it-date-toggle" aria-expanded={open} aria-controls={bodyId}
        aria-invalid={issue?true:undefined} aria-describedby={issue?errorId:undefined}
        onClick={()=>{if(!open){setViewed('');setMonth(monthKey(day||today));setRetry(r=>r+1);}setOpen(v=>!v);}}>
        <span className="it-calendar-icon" aria-hidden="true"><i/></span>
        <span>{value?dates.format(dateFromDay(day))+' · '+time:t('it.chooseDateTime')}</span><span aria-hidden="true">{open?'⌃':'⌄'}</span>
      </button>
      {value&&<button type="button" className="it-date-clear" onClick={()=>onChange('')} aria-label={t('it.clearDate')}>×</button>}
    </div>
    <small className="it-time-zone">{t('it.barcelonaTime')}</small>
    <div className="it-reservation-note">
      <strong>{lesson?t('lessonForm.length'+length):t('it.reservedHours',{count:duration/60})}</strong>
      {value&&<span className="it-reservation-range">{t('it.reservationRange',{start:time,end})}{endMinute>=1440?' '+t('it.nextDayEnd'):''}</span>}
      {!lesson&&<small>{t('it.reservationNote')}</small>}
      {(routingEnabled||checked?.routing||live?.routing)&&<><small>{t('it.routePending')}</small>{(checked?.routingProvider||live?.routingProvider||routingProvider)==='tmb'&&<small>{t('it.routeTmbAttribution')}</small>}</>}
    </div>
    {open&&<div id={bodyId} className="it-calendar-panel" role="group" aria-label={t('it.appointment')}>
      <div className="it-calendar-layout">
        <div className="it-calendar">
          <div className="it-month-bar">
            <button type="button" aria-label={t('it.previousMonth')} disabled={month<=monthKey(today)} onClick={()=>setMonth(m=>shiftMonth(m,-1))}>‹</button>
            <strong aria-live="polite">{months.format(dateFromDay(month+'-01'))}</strong>
            <button type="button" aria-label={t('it.nextMonth')} onClick={()=>setMonth(m=>shiftMonth(m,1))}>›</button>
          </div>
          <div className="it-days">
            {Array.from({length:7},(_,i)=><span className="it-weekday" key={i}>{weekdays.format(new Date(Date.UTC(2024,0,1+i,12)))}</span>)}
            {monthCells(month).map((d,i)=>d?<button type="button" key={d} disabled={!live?.days?.[d]?.length}
              className={d===today?'it-today':''} aria-label={dates.format(dateFromDay(d))} aria-pressed={d===shownDay}
              onClick={()=>chooseDay(d)}>{Number(d.slice(-2))}</button>:<span key={'empty'+i}/>)}
          </div>
        </div>
        {lesson?<div ref={hoursBox}><DayHours day={shownDay} starts={live?.days?.[shownDay]||[]} chosen={shownDay===day?time:''}
          minutes={duration} onPick={chooseHour}/></div>:<div className="it-time-panel">
          <p>{t('it.bookingStartTime')}</p>
          {selected?<div className="it-wheels">
            <TimeWheel label={t('it.hours')} options={hours} value={hour} onChange={h=>{
              const options=starts.filter(s=>Number(s.slice(0,2))===h);
              onChange(day+' '+(options.find(s=>s.endsWith(':'+pad(minute)))||options[0]));
            }}/>
            <span className="it-time-colon" aria-hidden="true">:</span>
            <TimeWheel label={t('it.minutes')} options={minutes} value={minute} onChange={m=>onChange(day+' '+pad(hour)+':'+pad(m))}/>
          </div>:<small>{t('it.selectAvailableDay')}</small>}
        </div>}
      </div>
      {!live&&<p role="status">{t(failed?'connection.unavailable':'it.loadingAvailability')}{failed&&<button type="button" onClick={()=>setRetry(r=>r+1)}>{t('lessons.retry')}</button>}</p>}
      {live&&!Object.values(live.days).some(times=>times.length)&&<p role="status">{t(live.bookingPaused?'clientAuth.bookingPaused':'it.noAvailableTimes')}</p>}
      {!lesson&&Number.isInteger(live?.opens)&&Number.isInteger(live?.closes)&&<small>{t('it.workingHours',{start:clockLabel(live.opens),end:clockLabel(live.closes)})}</small>}
      {!lesson&&<small>{t('it.lastStartNote')}</small>}
      <small>{t((mode==='remote'||(mode==='advice'||lesson)&&method==='online')?'it.leadThreeHours':'it.leadNextDay')}</small>
      {!lesson&&<button type="button" className="it-calendar-done" disabled={!selected} onClick={()=>setOpen(false)}>{t('it.applyDate')}</button>}
    </div>}
    {checking&&!open&&<small className="it-time-check" role="status">{t('it.checkingTime')}</small>}
    {checkFailed&&!open&&<div className="it-time-conflict" role="status">
      <small>{t('it.checkTimeFailed')}</small>
      <button type="button" onClick={()=>setRetry(r=>r+1)}>{t('lessons.retry')}</button>
    </div>}
    {issue&&<div className="it-time-conflict">
      <small id={errorId} className="it-input-error" role="alert">{t('it.validation.'+issue)}</small>
      {['timeUnavailable','routeTimeUnavailable'].includes(issue)&&<>
        {nearest.length>0&&<div className="it-time-alternatives">
          <small>{t('it.nearestTimes')}</small>
          <div>{nearest.map(v=><button type="button" key={v}
            onClick={()=>{setMonth(monthKey(v));onChange(v);}}>{dates.format(dateFromDay(v.slice(0,10)))} · {v.slice(11)}</button>)}</div>
        </div>}
        <button type="button" onClick={chooseOther}>{t('it.chooseOtherTime')}</button>
      </>}
    </div>}
  </div>;
}
