import { useTranslation } from 'react-i18next';
import { MADRID } from './cabinetData.mjs';

// 2024-01-01 was a Monday, the same first day as on the server.
const weekdayName = (locale, weekday) => new Intl.DateTimeFormat(locale, { weekday: 'long', timeZone: 'UTC' }).format(new Date(Date.UTC(2024, 0, 1 + weekday, 12)));
const languageName = (names, code) => { const name = names.of(code); return name.charAt(0).toLocaleUpperCase() + name.slice(1); };
const Repeat = () => <svg aria-hidden="true" width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
  <path d="M4 9V8a3 3 0 0 1 3-3h9M13 2l3 3-3 3M16 11v1a3 3 0 0 1-3 3H4M7 18l-3-3 3-3" /></svg>;

export function weeklyTime(start, locale) {
  const part = options => new Intl.DateTimeFormat(locale, { timeZone: MADRID, ...options }).format(new Date(start));
  return part({ weekday: 'long' }) + ', ' + part({ hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
}

export function WeeklyMark() {
  const { t } = useTranslation();
  return <span className="cab-weekly-mark"><Repeat />{t('lessonCabinet.weekly')}</span>;
}

// The usual times of a client, each with its own switch.
export default function WeeklyLessons({ series, allowed, locale, names, busy, stop }) {
  const { t } = useTranslation();
  const active = series.filter(s => s.active);
  const day = new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'long', timeZone: 'UTC' });
  if (!active.length) return <p className="cab-weekly-hint"><Repeat /><span>{t(allowed ? 'lessonCabinet.weeklyReady' : 'lessonCabinet.weeklyLater')}</span></p>;
  return <div className="cab-weekly">{active.map(s => <section key={s.id} aria-label={t('lessonCabinet.weekly')}>
    <span className="cab-weekly-icon"><Repeat /></span>
    <div>
      <strong>{t('lessonCabinet.weekly')}: {weekdayName(locale, s.weekday)}, {s.clock}</strong>
      <p>{[languageName(names, s.target), t('cabinet.minuteCount', { count: s.duration }), s.learner].filter(Boolean).join(' · ')}</p>
      {s.skipped.length > 0 && <p className="cab-weekly-skipped">{t('lessonCabinet.skipped', { dates: s.skipped.map(d => day.format(new Date(d + 'T12:00:00Z'))).join(', ') })}</p>}
    </div>
    <button type="button" disabled={busy} onClick={() => stop(s)}>{t('lessonCabinet.stop')}</button>
  </section>)}</div>;
}
