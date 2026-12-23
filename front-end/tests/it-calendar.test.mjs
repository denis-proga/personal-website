import test from 'node:test';
import assert from 'node:assert/strict';
import { madridParts, monthCells, shiftMonth, validPreference } from '../src/pages/ITDesk/calendar.mjs';

test('calendar uses Madrid wall time and Monday-first cells across month/year boundaries',()=>{
  assert.deepEqual(madridParts(new Date('2026-12-31T23:30:00Z')),{day:'2027-01-01',time:'00:30'});
  assert.deepEqual(madridParts(new Date('2027-07-14T22:30:00Z')),{day:'2027-07-15',time:'00:30'});
  assert.equal(shiftMonth('2026-12',1),'2027-01');
  assert.equal(shiftMonth('2027-01',-1),'2026-12');
  const feb=monthCells('2028-02');
  assert.equal(feb[0],null);
  assert.equal(feb[1],'2028-02-01');
  assert.equal(feb.at(-1),'2028-02-29');
});
test('date/time preference rejects nonexistent, past and DST-gap wall times',()=>{
  const now=new Date('2026-12-20T08:30:00Z');
  assert.equal(validPreference('2026-12-20 09:30',now),false);
  assert.equal(validPreference('2026-12-20 09:31',now),true);
  assert.equal(validPreference('2027-02-29 10:00',now),false);
  assert.equal(validPreference('2027-01-01 24:00',now),false);
  assert.equal(validPreference('2027-01-01 13:60',now),false);
  assert.equal(validPreference('2027-03-28 02:30',now),false);
  assert.equal(validPreference('2027-03-28 03:30',now),true);
});

import { OPEN,CLOSE,HALF_HOURS,plusDays,weekStart,clockLabel,percentage,pastUntil,validateWeek } from '../src/pages/ITDesk/weeklyCalendar.mjs';

function exampleWeek(offset=0) {
  const today='2026-12-31';
  const first=weekStart(today,offset);
  return {version:1,week:offset,weekStart:first,now:'2026-12-31T14:15:00Z',today,
    opens:OPEN,closes:CLOSE,days:Array.from({length:7},(_,i)=>({date:plusDays(first,i),busy:i===0?[[450,510],[525,600]]:[]}))};
}
test('weekly grid has Monday to Sunday, 36 half-hours, correct midnight and 15-minute positioning',()=>{
  assert.equal(weekStart('2026-12-20'),'2026-12-14');
  assert.equal(weekStart('2026-12-21'),'2026-12-21');
  assert.equal(weekStart('2026-12-31',1),'2027-01-04');
  assert.equal(weekStart('2028-02-29'),'2028-02-28');
  assert.equal(HALF_HOURS.length,37);
  assert.equal(clockLabel(OPEN),'06:00');
  assert.equal(clockLabel(CLOSE),'00:00');
  assert.equal(clockLabel(1440+30),'00:30');
  assert.equal(percentage(CLOSE),100);
  assert.equal(percentage(375),15/1080*100);
  assert.equal(pastUntil('2026-12-31',{day:'2026-12-31',time:'15:15'}),915);
  assert.equal(pastUntil('2026-12-30',{day:'2026-12-31',time:'15:15'}),CLOSE);
  assert.equal(pastUntil('2027-01-01',{day:'2026-12-31',time:'15:15'}),OPEN);
});
test('public calendar validates ordering, week identity, Barcelona day and bounded intervals',()=>{
  const data=exampleWeek();
  const valid=validateWeek(data,0);
  assert.equal(valid.weekStart,'2026-12-28');
  assert.deepEqual(valid.days[0].busy,[[450,510],[525,600]]);
  assert.equal(validateWeek(exampleWeek(4),4).weekStart,'2027-01-25');
  for(const change of [
    {...data,week:1},{...data,weekStart:'2026-12-21'},{...data,today:'2026-12-30'},
    {...data,days:data.days.slice(0,6)},{...data,closes:1380},
    ...[[[359,450]],[[1380,1441]],[[450,450]],[[500,600],[550,650]],[[450.5,500]]]
      .map(busy=>({...data,days:[{...data.days[0],busy},...data.days.slice(1)]})),
  ])assert.throws(()=>validateWeek(change,0));
  const privateData=exampleWeek();
  privateData.days[0].name='secret';
  privateData.email='secret';
  assert.equal(JSON.stringify(validateWeek(privateData,0)).includes('secret'),false);
});

import { stillSelectable } from '../src/pages/ITDesk/weeklyCalendar.mjs';
test('only server-issued minimum one-hour starts are selectable, including lead time',()=>{
  const data=exampleWeek();
  data.days[4].busy=[[900,990]];
  data.days[4].starts=[840,990,1020,1380];
  assert.deepEqual(validateWeek(data,0).days[4].starts,[840,990,1020,1380]);
  assert.deepEqual(validateWeek(exampleWeek(),0).days[4].starts,[]);
  for(const starts of [[870],[990,990],[1005],[1410],[330]]){
    const changed=structuredClone(data);changed.days[4].starts=starts;
    assert.throws(()=>validateWeek(changed,0));
  }
  assert.equal(stillSelectable('2027-01-01',1200,Date.parse('2027-01-01T16:00:00Z')),true);
  assert.equal(stillSelectable('2027-01-01',1200,Date.parse('2027-01-01T16:00:01Z')),false);
  assert.equal(stillSelectable('2027-07-01',1200,Date.parse('2027-07-01T15:00:00Z')),true);
});

import { slotReason, emptySlices } from '../src/pages/ITDesk/weeklyCalendar.mjs';

test('unavailable cell reasons use exact Madrid lead time, including midnight',()=>{
  const now=Date.parse('2026-12-23T09:04:00Z'); // 10:04 in Barcelona
  assert.equal(slotReason('2026-12-22',720,now,[]),'past');
  assert.equal(slotReason('2026-12-23',600,now,[]),'past');
  assert.equal(slotReason('2026-12-23',780,now,[780]),'tooSoon');
  assert.equal(slotReason('2026-12-23',810,now,[810]),'free');
  assert.equal(slotReason('2026-12-23',840,now,[]),'noHour');
  assert.equal(slotReason('2026-12-23',1380,now,[1380]),'free');
  assert.equal(slotReason('2026-12-23',1410,now,[]),'noHour');
  assert.equal(slotReason('2026-12-24',360,Date.parse('2026-12-23T23:30:00Z'),[360]),'free');
  const summer=Date.parse('2027-07-14T07:30:01Z');
  assert.equal(slotReason('2027-07-14',750,summer,[750]),'tooSoon');
  assert.equal(slotReason('2027-07-14',780,summer,[780]),'free');
});

test('busy blocks own the whole occupied interval even at partial cells',()=>{
  assert.deepEqual(emptySlices(480,510,[[480,720]]),[]);
  assert.deepEqual(emptySlices(900,930,[[915,1035]]),[[900,915]]);
  assert.deepEqual(emptySlices(1020,1050,[[915,1035]]),[[1035,1050]]);
  assert.deepEqual(emptySlices(480,510,[[490,500]]),[[480,490],[500,510]]);
  assert.deepEqual(emptySlices(480,510,[]),[[480,510]]);
});
