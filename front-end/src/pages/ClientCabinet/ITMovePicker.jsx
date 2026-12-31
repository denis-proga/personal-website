import {useEffect,useState} from 'react';
import {useTranslation} from 'react-i18next';
import resilientGet from '../../api/resilientGet';
import {dateFromDay,madridParts,monthKey,shiftMonth} from '../ITDesk/calendar.mjs';
import {clockLabel} from '../ITDesk/weeklyCalendar.mjs';
import DayHours from '../ITDesk/DayHours';

export default function ITMovePicker({item,now,busy,submit,close}){
  const {t,i18n}=useTranslation();
  const locale=i18n.resolvedLanguage||'en';
  const today=monthKey(madridParts(new Date(now)).day);
  const [month,setMonth]=useState(monthKey(madridParts(new Date(item.start)).day));
  const [data,setData]=useState(null),[error,setError]=useState(''),[revision,setRevision]=useState(0);
  const [day,setDay]=useState(''),[time,setTime]=useState('');
  useEffect(()=>{
    const controller=new AbortController();
    setData(null);setDay('');setTime('');setError('');
    resilientGet((item.kind==='lesson'?'lessons':'it')+'/move/'+item.id+'/availability/',{params:{month},signal:controller.signal},d=>{
      if(!d?.days || !Number.isInteger(d.duration) || d.duration<15 || d.duration>1440 ||
          !Number.isFinite(Date.parse(d.expectedStart)) || d.expectedDuration!==d.duration ||
          Object.entries(d.days).some(([date,times])=>!date.startsWith(month)||!Array.isArray(times)||
            times.some(t=>!/^([01]\d|2[0-3]):(00|15|30|45)$/.test(t))))throw new Error('Invalid move availability');
      return d;
    }).then(d=>{
      if(controller.signal.aborted)return;
      if(Date.parse(d.expectedStart)!==Date.parse(item.start)||d.expectedDuration!==item.duration){
        setError('cabinet.changed');return;
      }
      setData(d);
      setDay(Object.keys(d.days).find(k=>d.days[k].length)||'');
    }).catch(e=>{
      if(controller.signal.aborted)return;
      setError(e.response?.data?.code==='changeTooLate'?'cabinet.tooLate':
        [401,404,409].includes(e.response?.status)?'cabinet.changed':'connection.unavailable');
    });
    return ()=>controller.abort();
  },[month,item.id,item.start,item.duration,revision]);
  const formatMonth=new Intl.DateTimeFormat(locale,{month:'long',year:'numeric',timeZone:'UTC'});
  const formatDay=new Intl.DateTimeFormat(locale,{weekday:'short',day:'numeric',month:'long',timeZone:'UTC'});
  const days=data?Object.keys(data.days).filter(d=>data.days[d].length):[];
  const valid=!!(day&&time&&data?.days[day]?.includes(time));
  const end=valid?Number(time.slice(0,2))*60+Number(time.slice(3))+item.duration:0;
  return <div className="cab-move-picker">
    <div className="cab-move-month">
      <button type="button" aria-label={t('it.previousMonth')} disabled={busy||month<=today} onClick={()=>setMonth(m=>shiftMonth(m,-1))}>‹</button>
      <strong aria-live="polite">{formatMonth.format(dateFromDay(month+'-01'))}</strong>
      <button type="button" aria-label={t('it.nextMonth')} disabled={busy||month>='9998-12'} onClick={()=>setMonth(m=>shiftMonth(m,1))}>›</button>
    </div>
    {error?<p role="alert">{t(error)} {error==='connection.unavailable'&&<button onClick={()=>setRevision(n=>n+1)}>{t('lessons.retry')}</button>}</p>:
      !data?<p role="status">{t('connection.connecting')}</p>:<>
        {data.routing&&<><p className="cab-muted">{t('it.routePending')}</p>{data.routingProvider==='tmb'&&<p className="cab-muted">{t('it.routeTmbAttribution')}</p>}</>}
        {data.bookingPaused&&<p role="status">{t('clientAuth.bookingPaused')}</p>}
        <label>{t('cabinet.newDate')}<select value={day} disabled={!days.length||busy} onChange={e=>{setDay(e.target.value);setTime('');}}>
          {!days.length&&<option value="">{t('lessons.none')}</option>}
          {days.map(d=><option key={d} value={d}>{formatDay.format(dateFromDay(d))}</option>)}
        </select></label>
        <p className="cab-muted">{t('it.bookingStartTime')} · {t('it.barcelonaTime')}</p>
        {item.kind==='lesson'?<DayHours day={day} starts={data.days[day]||[]} chosen={time} minutes={item.duration} onPick={setTime}/>:<div className="cab-move-times" role="group" aria-label={t('it.bookingStartTime')}>
          {(data.days[day]||[]).map(start=><button type="button" key={start} disabled={busy} aria-pressed={time===start} onClick={()=>setTime(start)}>{start}</button>)}
        </div>}
        {valid&&<p className="cab-summary">{t('it.reservationRange',{start:time,end:clockLabel(end)})} · {t('cabinet.minuteCount',{count:item.duration})}</p>}
      </>}
    <div className="cab-dialog-actions">
      <button type="button" disabled={busy} onClick={close}>{t('lessons.close')}</button>
      <button type="button" className="cab-primary" disabled={busy||!valid} onClick={()=>submit({preferred:day+' '+time,expectedStart:item.start,expectedDuration:item.duration})}>{t('cabinet.confirmMove')}</button>
    </div>
  </div>;
}
