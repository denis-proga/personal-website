// Rules of the lesson form. backend/lessons/lesson_booking.py has the last word.
import { validPhone } from '../ITDesk/phone.mjs';
import { validPreference } from '../ITDesk/calendar.mjs';
import { provinceProblem } from '../ITDesk/serviceArea.mjs';

export const LENGTHS = [60, 90, 120];
export const LEVELS = ['A0', 'A1', 'A2', 'B1', 'B2', 'C1', 'C2', 'unknown'];
export const RELATIONS = ['mother', 'father', 'guardian'];
export const MIN_FAMILY = 2;
export const MAX_FAMILY = 4;
export const emptyPerson = () => ({ name: '', age: '', level: '' });
const REQUIRED_ADDRESS = ['city', 'province', 'street', 'street_number', 'address_kind'];

export function ageProblem(age, who) {
  if (!String(age).trim()) return 'required';
  const years = Number(age);
  if (!Number.isInteger(years) || years < 3 || years > 99) return 'age';
  if (who === 'child' && years > 17) return 'childAge';
  // From 14 a person may agree to the use of their own data in Spain.
  return who === 'me' && years < 14 ? 'askParent' : '';
}
export const hasMinor = people => people.some(p => /^\d{1,2}$/.test(p.age) && Number(p.age) < 18);

// Problems in the order of the form: the first one receives the focus.
export function lessonErrors(form) {
  const found = {};
  const need = (field, value) => { if (!String(value || '').trim()) found[field] = 'required'; };
  if (form.place === 'home') {
    for (const field of REQUIRED_ADDRESS) need(field, form.address[field]);
    const problem = provinceProblem(form.address.province);
    if (problem) found.province = problem;
  }
  if (!form.preferred) found.preferred = 'chooseTime';
  else if (!validPreference(form.preferred)) found.preferred = 'futureTime';
  form.people.forEach((person, i) => {
    need(`person-${i}-name`, person.name);
    const age = ageProblem(person.age, form.who);
    if (age) found[`person-${i}-age`] = age;
    need(`person-${i}-level`, person.level);
  });
  if (form.who !== 'me') need('contact_name', form.contact);
  if (form.who === 'child') need('contact_relation', form.relation);
  if (!form.phone.digits) found.phone = 'required';
  else if (!validPhone(form.phone.code, form.phone.digits)) found.phone = 'phone';
  if (!form.email.trim()) found.email = 'required';
  else if (!/^\S+@\S+\.\S+$/.test(form.email.trim())) found.email = 'email';
  if (form.who !== 'me' && hasMinor(form.people) && !form.guardian) found.guardian_confirmed = 'consent';
  return found;
}

export function lessonFields(form) {
  const home = form.place === 'home';
  const child = form.who !== 'me' && hasMinor(form.people);
  return {
    source: form.source, target: form.target, duration: form.minutes, preferred: form.preferred,
    who: form.who, consultation_mode: form.place, language: form.language, wishes: form.wishes.trim(),
    participants: JSON.stringify(form.people.map(p => ({ name: p.name.trim(), age: Number(p.age), level: p.level }))),
    contact_name: form.who === 'me' ? '' : form.contact.trim(),
    contact_relation: form.who === 'child' ? form.relation : '',
    guardian_confirmed: child && form.guardian ? 'true' : '',
    phone: `+${form.phone.code} ${form.phone.digits}`,
    rememberProfile: form.remember ? 'true' : '',
    ...(home ? Object.fromEntries(Object.entries(form.address).filter(([, v]) => v)) : {}),
  };
}
