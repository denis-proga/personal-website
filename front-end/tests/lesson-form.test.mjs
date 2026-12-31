import test from 'node:test';
import assert from 'node:assert/strict';
import { ageProblem, emptyPerson, hasMinor, lessonErrors, lessonFields } from '../src/pages/Lessons/lessonForm.mjs';
import { dayHours } from '../src/pages/ITDesk/dayHours.mjs';

const future = `${new Date().getUTCFullYear() + 1}-06-10 17:00`;
const form = extra => ({ place: 'online', address: {}, minutes: 90, preferred: future, source: 'ru', target: 'es', who: 'me',
  people: [{ name: ' Ana ', age: '30', level: 'B1' }], contact: 'Old', relation: 'mother', guardian: true,
  phone: { code: '34', digits: '612345678' }, email: 'a@example.invalid', wishes: ' ', remember: false, language: 'ru', ...extra });

test('ages follow the kind of booking', () => {
  assert.deepEqual(['', '2', '100', '3.5'].map(v => ageProblem(v, 'family')), ['required', 'age', 'age', 'age']);
  assert.equal(ageProblem('18', 'child'), 'childAge');
  assert.equal(ageProblem('13', 'me'), 'askParent');
  assert.equal(ageProblem('14', 'me'), '');
  assert.equal(hasMinor([{ age: '40' }, { age: '' }]), false);
  assert.equal(hasMinor([{ age: '40' }, { age: '17' }]), true);
});
test('only visible fields are checked and sent', () => {
  assert.deepEqual(lessonErrors(form()), {});
  const sent = lessonFields(form({ address: { city: 'Sabadell' } }));
  assert.equal(sent.city, undefined);
  assert.equal(sent.contact_name + sent.contact_relation + sent.guardian_confirmed, '');
  assert.deepEqual(JSON.parse(sent.participants), [{ name: 'Ana', age: 30, level: 'B1' }]);
});
test('a child needs a responsible adult', () => {
  const found = lessonErrors(form({ who: 'child', people: [{ name: 'Max', age: '9', level: 'A0' }], contact: '', relation: '', guardian: false }));
  assert.deepEqual(Object.keys(found), ['contact_name', 'contact_relation', 'guardian_confirmed']);
});
test('home needs a served address and errors keep the order of the form', () => {
  const found = lessonErrors(form({ place: 'home', address: { province: 'Madrid' }, preferred: '', people: [emptyPerson()], phone: { code: '34', digits: '1' }, email: 'x' }));
  assert.equal(found.province, 'provinceNotServed');
  assert.deepEqual(Object.keys(found), ['city', 'street', 'street_number', 'address_kind', 'province', 'preferred',
    'person-0-name', 'person-0-age', 'person-0-level', 'phone', 'email']);
});
test('a day shows half hours and never hides a gap', () => {
  assert.deepEqual(dayHours(['09:15', '09:30', '09:45', '10:00', '13:45', '18:00', '18:15']),
    [{ part: 'morning', times: ['09:15', '09:30', '10:00'] }, { part: 'afternoon', times: ['13:45'] }, { part: 'evening', times: ['18:00'] }]);
  assert.deepEqual(dayHours(['18:00', '18:15'], '18:15'), [{ part: 'evening', times: ['18:00', '18:15'] }]);
  assert.deepEqual(dayHours([]), []);
});
