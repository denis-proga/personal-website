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
