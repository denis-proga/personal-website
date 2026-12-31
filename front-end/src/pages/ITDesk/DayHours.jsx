import { useTranslation } from 'react-i18next';
import { dateFromDay } from './calendar.mjs';
import { dayHours } from './dayHours.mjs';
import { clockLabel } from './weeklyCalendar.mjs';

// All free starts of one day at once, a press chooses the time.
export default function DayHours({ day, starts, chosen, minutes, onPick }) {
  const { t, i18n } = useTranslation();
  const title = new Intl.DateTimeFormat(i18n.resolvedLanguage, { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC' });
  if (!starts.length) return <div className="day-hours"><small role="status">{t('it.selectAvailableDay')}</small></div>;
  return <div className="day-hours">
    <p aria-live="polite">{title.format(dateFromDay(day))}</p>
    {dayHours(starts, chosen).map(({ part, times }) => <div key={part} role="group" aria-label={t('lessonForm.' + part)}>
      <small aria-hidden="true">{t('lessonForm.' + part)}</small>
      <div>{times.map(time => <button type="button" key={time} aria-pressed={time === chosen}
        aria-label={time + '–' + clockLabel(Number(time.slice(0, 2)) * 60 + Number(time.slice(3)) + minutes)} onClick={() => onPick(time)}>{time}</button>)}</div>
    </div>)}
  </div>;
}
