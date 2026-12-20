import { useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { madridParts, dateFromDay, dayKey, monthKey, shiftMonth, monthCells, validPreference } from './calendar.mjs';

const pad = n => String(n).padStart(2,'0');
const rowHeight = 38;

function TimeWheel({ label, value, max, onChange }) {
  const wheel = useRef(null);
  // Only react to an actual external change, not the intermediate native scroll.
  useLayoutEffect(() => {
    const el = wheel.current;
    if (el && Math.round(el.scrollTop / rowHeight) !== value) el.scrollTop = value * rowHeight;
  }, [value]);
  function select(index) {
    const next = Math.max(0, Math.min(max,index));
    wheel.current.scrollTop = next * rowHeight;
    onChange(next);
  }
  return <div className="it-wheel-frame">
    <span className="it-wheel-label">{label}</span>
    <div className="it-wheel-mask">
      <div className="it-wheel-line" aria-hidden="true"/>
      <div ref={wheel} className="it-time-wheel" role="spinbutton" tabIndex={0}
        aria-label={label} aria-valuemin={0} aria-valuemax={max} aria-valuenow={value} aria-valuetext={pad(value)}
        onScroll={e => {
          const index = Math.max(0,Math.min(max,Math.round(e.currentTarget.scrollTop/rowHeight)));
          if (index!==value) onChange(index);
        }}
        onKeyDown={e => {
          const increment = {ArrowUp:1,ArrowDown:-1,PageUp:5,PageDown:-5}[e.key];
          if (increment !== undefined || e.key==='Home' || e.key==='End') {
            e.preventDefault();
            select(e.key==='Home'?0:e.key==='End'?max:value+increment);
          }
        }}>
        {Array.from({length:max+1},(_,n) => <div key={n} aria-hidden="true"
          className={n===value?'is-selected':''} onClick={()=>select(n)}>{pad(n)}</div>)}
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
