// Treat selections as Madrid wall-clock preferences, not reserved UTC slots.
const madridFormatter = new Intl.DateTimeFormat('en-CA', {
    timeZone:'Europe/Madrid', year:'numeric', month:'2-digit', day:'2-digit',
    hour:'2-digit', minute:'2-digit', hourCycle:'h23',
});
export function madridParts(date = new Date()) {
  const parts = Object.fromEntries(madridFormatter.formatToParts(date).map(({type,value}) => [type,value]));
  return { day: `${parts.year}-${parts.month}-${parts.day}`, time: `${parts.hour}:${parts.minute}` };
}
export function dateFromDay(day) {
  return new Date(day + 'T12:00:00Z');
}
export function dayKey(date) {
  return date.toISOString().slice(0,10);
}
export function monthKey(day) { return day.slice(0,7); }
export function shiftMonth(month, amount) {
  const [year,m] = month.split('-').map(Number);
  return new Date(Date.UTC(year,m-1+amount,1,12)).toISOString().slice(0,7);
}
export function monthCells(month) {
  const [year,m] = month.split('-').map(Number);
  const first = new Date(Date.UTC(year,m-1,1,12));
  const offset = (first.getUTCDay()+6)%7;
  const count = new Date(Date.UTC(year,m,0,12)).getUTCDate();
  return [...Array(offset).fill(null), ...Array.from({length:count}, (_,i) =>
    dayKey(new Date(Date.UTC(year,m-1,i+1,12))))];
}
export function validPreference(value, now = new Date()) {
  if (!/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(value)) return false;
  const [day,time] = value.split(' ');
  const [hour,minute] = time.split(':').map(Number);
  const parsed = dateFromDay(day);
  if (!Number.isFinite(parsed.getTime()) || dayKey(parsed)!==day || hour>23 || minute>59) return false;
  const utc = Date.parse(day+'T'+time+':00Z');
  const exists = [60,120].some(offset => {
    const local = madridParts(new Date(utc-offset*60000));
    return local.day===day && local.time===time;
  });
  if (!exists) return false;
  const current = madridParts(now);
  return value > `${current.day} ${current.time}`;
}
