import {test} from 'node:test';
import assert from 'node:assert/strict';
import {callingCodes,formatPhone,validPhone,parseInternational} from '../src/pages/ITDesk/phone.mjs';
import {readFileSync} from 'node:fs';
test('country code choices, national formatting and length checks',()=>{
  assert.equal(new Set(callingCodes).size,callingCodes.length);
  assert.equal(formatPhone('34','531433115'),'531 433 115');
  assert.equal(formatPhone('380','671234567'),'67 123 45 67');
  assert.equal(formatPhone('1','2025550100'),'202 555 0100');
  assert.deepEqual(parseInternational('+380 (67) 123-45-67'),{code:'380',digits:'671234567'});
  assert.deepEqual(parseInternational('0034 531 433 115'),{code:'34',digits:'531433115'});
  assert.equal(parseInternational('+999 123456789'),null);
  assert.equal(validPhone('34','531433115'),true);
  assert.equal(validPhone('380','671234567'),true);
  assert.equal(validPhone('34','123'),false);
  assert.equal(validPhone('34','5314331151'),false);
  assert.equal(validPhone('49','15112345678'),true);
  assert.equal(validPhone('999','123456789'),false);
  assert.equal(validPhone('49','123456789012345'),false);
});
test('server and frontend use the same list of international dialling codes',()=>{
  const server=readFileSync(new URL('../../backend/itdesk/phone.py',import.meta.url),'utf8');
  const block=server.split('CALLING_CODES = set(')[1].split('.split())')[0];
  const codes=[...block.matchAll(/'([\d ]+)'/g)].flatMap(m=>m[1].trim().split(' '));
  assert.deepEqual(codes,callingCodes);
});
