import { useState } from 'react';

const madrid = 'Europe/Madrid';
const dayKey = new Intl.DateTimeFormat('sv-SE', { timeZone: madrid, dateStyle: 'short' });

export default function SlotPicker({ slots, value, onChange, locale, label }) {
  const [pickedDay, setDay] = useState('');
  const days = new Map(slots.map(slot => [dayKey.format(new Date(slot.start)), slot.start]));
  const selected = slots.find(slot => String(slot.id) === value);
  const day = selected ? dayKey.format(new Date(selected.start)) : days.has(pickedDay) ? pickedDay : days.keys().next().value;
  const dayName = new Intl.DateTimeFormat(locale, {timeZone:madrid, weekday:'short', day:'numeric', month:'short', year:'numeric'});
  const time = new Intl.DateTimeFormat(locale, {timeZone:madrid, hour:'2-digit', minute:'2-digit'});
  return <section className="lesson-slots">
    <label>{label('time')}
      <select value={day || ''} disabled={!days.size} onChange={event => { setDay(event.target.value); onChange(''); }}>
        {!days.size && <option value="">{label('none')}</option>}
        {Array.from(days, ([key, start]) => <option key={key} value={key}>{dayName.format(new Date(start))}</option>)}
      </select>
    </label>
    <div>{slots.filter(slot => dayKey.format(new Date(slot.start)) === day).map(slot =>
      <button key={slot.id} type="button" aria-pressed={String(slot.id) === value}
        onClick={() => onChange(String(slot.id))}>{time.format(new Date(slot.start))} · {slot.duration} min</button>)}</div>
  </section>;
}
