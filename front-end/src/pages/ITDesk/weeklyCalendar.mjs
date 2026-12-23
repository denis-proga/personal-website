import { dateFromDay, dayKey, madridParts } from './calendar.mjs';

export const OPEN = 360;
export const CLOSE = 1440;
export const LAST_WEEK = 4;
export const HALF_HOURS = Array.from({length:(CLOSE-OPEN)/30+1},(_,i)=>OPEN+i*30);
export function plusDays(day, n) {
  const date=dateFromDay(day);
  date.setUTCDate(date.getUTCDate()+n);
  return dayKey(date);
}
export function weekStart(day, offset=0) {
  return plusDays(day, -((dateFromDay(day).getUTCDay()+6)%7) + offset*7);
}
export function minuteOfDay(time) {
  const [hours,minutes]=time.split(':').map(Number);
  return hours*60+minutes;
}
export function clockLabel(minute) {
  return String(Math.floor(minute/60)%24).padStart(2,'0')+':'+String(minute%60).padStart(2,'0');
}
function validDay(day) {
  return typeof day==='string' && /^\d{4}-\d{2}-\d{2}$/.test(day)
    && Number.isFinite(dateFromDay(day).getTime()) && dayKey(dateFromDay(day))===day;
}
export function validateWeek(data, offset) {
  if(data?.version!==1 || data.week!==offset || !validDay(data.today) || !validDay(data.weekStart)
    || typeof data.now!=='string' || !Number.isFinite(Date.parse(data.now))
    || madridParts(new Date(data.now)).day!==data.today || weekStart(data.today,offset)!==data.weekStart
    || data.opens!==OPEN || data.closes!==CLOSE || !Array.isArray(data.days) || data.days.length!==7)
    throw new Error('Invalid weekly schedule');
  // Validate and project only the fields needed for public display.
  const days=data.days.map((item,i)=>{
    if(item?.date!==plusDays(data.weekStart,i) || !Array.isArray(item.busy))throw new Error('Invalid day');
    let previous=OPEN;
    const busy=item.busy.map(range=>{
      if(!Array.isArray(range) || range.length!==2 || !range.every(Number.isInteger)
        || range[0]<previous || range[1]>CLOSE || range[0]>=range[1])throw new Error('Invalid interval');
      previous=range[1];
      return range;
    });
    // Older servers omit starts: retain the read-only calendar, never
    // infer clickable availability from visually empty space.
    let starts=[];
    if(item.starts!==undefined){
      if(!Array.isArray(item.starts))throw new Error('Invalid starts');
      let last=OPEN-30;
      starts=item.starts.map(start=>{
        if(!Number.isInteger(start)||start<OPEN||start>CLOSE-60||start%30||start<=last
          ||busy.some(([from,to])=>start<to&&start+60>from)
          ||!stillSelectable(item.date,start,Date.parse(data.now)))
          throw new Error('Invalid selectable start');
        last=start;
        return start;
      });
    }
    return {date:item.date,busy,starts};
  });
  return {week:offset,weekStart:data.weekStart,now:data.now,today:data.today,days,bookingPaused:data.bookingPaused===true};
}
export function percentage(minute) { return (minute-OPEN)/(CLOSE-OPEN)*100; }
export function pastUntil(day, now) {
  return day<now.day?CLOSE:day>now.day?OPEN:Math.max(OPEN,Math.min(CLOSE,minuteOfDay(now.time)));
}

// No browser-clock assumptions: compare to the server's UTC clock estimate,
// and resolve the Barcelona wall time across summer/winter transitions.
function wallInstants(day,start) {
  const time=clockLabel(start);
  const local=Date.parse(day+'T'+time+':00Z');
  return [60,120].map(offset=>local-offset*60000).filter(instant=>{
    const wall=madridParts(new Date(instant));
    return wall.day===day&&wall.time===time;
  });
}
export function stillSelectable(day,start,serverNow) {
  return wallInstants(day,start).some(instant=>instant>=serverNow+3*3600000);
}

// Reason for an empty half-hour target; only server-listed starts are
// bookable. Use precise server time, not the visitor's device clock.
export function slotReason(day,start,serverNow,starts,paused=false) {
  const instants=wallInstants(day,start);
  if(instants.length && instants.every(instant=>instant<serverNow)) return 'past';
  if(paused)return 'night';
  if(instants.length && !stillSelectable(day,start,serverNow)) return 'tooSoon';
  if(start>CLOSE-60) return 'noHour';
  return starts.includes(start)&&stillSelectable(day,start,serverNow)?'free':'noHour';
}

// Subtract registered ranges, including quarter-hour boundaries. No
// individual cell may overlay or steal a hit target from an occupied block.
export function emptySlices(start,end,busy) {
  const slices=[];
  let cursor=start;
  for(const [from,to] of busy) {
    if(to<=cursor)continue;
    if(from>=end)break;
    if(from>cursor)slices.push([cursor,Math.min(end,from)]);
    cursor=Math.max(cursor,to);
    if(cursor>=end)break;
  }
  if(cursor<end)slices.push([cursor,end]);
  return slices;
}
