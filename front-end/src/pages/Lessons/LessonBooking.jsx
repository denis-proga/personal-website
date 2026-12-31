import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import HomeAddress from '../ITDesk/HomeAddress';
import PhoneField from '../ITDesk/PhoneField';
import { BookingTime } from '../ITDesk/PreferredTime';
import { LockedEmail, RequestField } from '../ITDesk/formValidation';
import { parseInternational } from '../ITDesk/phone.mjs';
import { provinceProblem } from '../ITDesk/serviceArea.mjs';
import LanguageSelect from './LanguageSelect';
import { LENGTHS, LEVELS, MAX_FAMILY, MIN_FAMILY, RELATIONS, emptyPerson, hasMinor, lessonErrors, lessonFields } from './lessonForm.mjs';

const icons = {
  online: <path d="M3 5h18v11H3zM9 20h6M12 16v4" />,
  home: <path d="M4 11l8-7 8 7M6 9.5V20h12V9.5M10 20v-6h4v6" />,
};

function Choices({ legend, name, value, options, onChange }) {
  return <fieldset className="it-consultation-mode">
    <legend>{legend}</legend>
    <div className="it-choice-row" data-count={options.length}>
      {options.map(o => <label key={o.value} className="it-choice" data-active={value === o.value}>
        <input type="radio" name={name} value={o.value} checked={value === o.value} onChange={() => onChange(o.value)} />
        {icons[o.value] && <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
          strokeWidth="1.7" strokeLinejoin="round" strokeLinecap="round">{icons[o.value]}</svg>}
        <span>{o.name}</span>
      </label>)}
    </div>
  </fieldset>;
}

export default function LessonBooking({ preferred: firstTime, source, target, languages, choosePair, closed, account, ready, busy,
  locationEnabled, locationStatus, csrf, serverErrors, clearServer, send, ask }) {
  const { t, i18n } = useTranslation();
  const label = key => t('lessonForm.' + key);
  const profile = account?.email ? account.profile : null;
  const [place, setPlace] = useState('online');
  const [address, setAddress] = useState({});
  const [minutes, setMinutes] = useState(60);
  const [preferred, setPreferred] = useState(firstTime || '');
  const [verified, setVerified] = useState(null);
  const [revision, setRevision] = useState(0);
  const [who, setWho] = useState('me');
  // Every kind of booking keeps its own people while the visitor compares.
  const [people, setPeople] = useState(() => ({
    me: [{ ...emptyPerson(), name: profile?.name || '' }], child: [emptyPerson()], family: [emptyPerson(), emptyPerson()],
  }));
  const [contact, setContact] = useState(profile?.name || '');
  const [relation, setRelation] = useState('');
  const [guardian, setGuardian] = useState(false);
  const [phone, setPhone] = useState(() => parseInternational(profile?.phone || '') || { code: '34', digits: '' });
  const [email, setEmail] = useState(account?.email || '');
  const [wishes, setWishes] = useState('');
  const [remember, setRemember] = useState(false);
  const [local, setLocal] = useState({});
  const form = useRef(null);
  const touched = useRef(new Set());
  const errors = { ...serverErrors, ...local };
  const message = field => errors[field] && t('it.validation.' + errors[field]);

  useEffect(() => {
    // The account may appear later: after a slow start or an email code.
    if (!account?.email) return;
    setEmail(account.email);
    const saved = account.profile || {};
    if (saved.name && !touched.current.has('person-0-name')) setPeople(p => p.me[0].name ? p : { ...p, me: [{ ...p.me[0], name: saved.name }] });
    if (saved.name && !touched.current.has('contact_name')) setContact(v => v || saved.name);
    const known = parseInternational(saved.phone || '');
    if (known && !touched.current.has('phone')) setPhone(v => v.digits ? v : known);
  }, [account?.email]);

  function clear(...fields) {
    fields.forEach(field => touched.current.add(field));
    setLocal(previous => Object.fromEntries(Object.entries(previous).filter(([field]) => !fields.includes(field))));
    fields.forEach(clearServer);
  }
  function schedule(change) {
    change(); setRevision(n => n + 1); clear('preferred');
  }
  const rows = people[who];
  function edit(index, field, value) {
    setPeople(p => ({ ...p, [who]: p[who].map((person, i) => i === index ? { ...person, [field]: value } : person) }));
    clear(`person-${index}-${field}`, 'participants', 'guardian_confirmed');
  }
  function changeWho(next) {
    setWho(next);
    clear(...Object.keys(errors).filter(field => /^person-|participants|contact|guardian/.test(field)));
  }
  function resize(change) {
    setPeople(p => ({ ...p, family: change(p.family) }));
    clear(...Object.keys(errors).filter(field => /^person-|participants/.test(field)));
  }
  function add() {
    const index = rows.length;
    resize(list => [...list, emptyPerson()]);
    requestAnimationFrame(() => form.current?.querySelector(`[data-field=person-${index}-name]`)?.focus());
  }

  const validationKey = [revision, place, minutes, preferred].join('/');
  const blockedTime = !!preferred && !(ready && verified?.key === validationKey && verified.valid && !errors.preferred);
  const outside = place === 'home' && provinceProblem(address.province) === 'provinceNotServed';
  const minor = who !== 'me' && hasMinor(rows);

  function submit(event) {
    event.preventDefault();
    if (blockedTime || outside || closed) return;
    const state = { place, address, minutes, preferred, source, target, who, people: rows, contact, relation, guardian,
      phone, email, wishes, remember, language: i18n.resolvedLanguage || 'en' };
    const found = lessonErrors(state);
    setLocal(found);
    const first = Object.keys(found)[0];
    if (first) {
      const box = form.current;
      const node = first === 'preferred' ? box.querySelector('.it-date-toggle') : first === 'phone' ? box.querySelector('[name=phone_local]')
        : first === 'address_kind' ? box.querySelector('.building-trigger') : box.querySelector(`[data-field="${first}"],[name="${first}"]`);
      node?.focus();
      return;
    }
    send(lessonFields(state), email.trim());
  }

  const input = (field, title, value, onChange, props = {}) => <RequestField label={title} error={errors[field]}>
    <input data-field={field} value={value} required maxLength="80" {...props} onChange={e => { onChange(e.target.value); clear(field); }} /></RequestField>;
  const level = (person, index, title) => <LanguageSelect label={title} field={`person-${index}-level`} placeholder={label('chooseLevel')}
    value={person.level} error={message(`person-${index}-level`)} onChange={value => edit(index, 'level', value)}
    options={LEVELS.map(value => ({ value, name: value === 'A0' ? 'A0 · ' + label('fromZero') : value === 'unknown' ? label('unknownLevel') : value }))} />;
  const age = { inputMode: 'numeric', maxLength: 2, autoComplete: 'off' };
  const digits = value => value.replace(/\D/g, '').slice(0, 2);

  return <form ref={form} className="it-form lesson-booking" noValidate onSubmit={submit}>
    <fieldset className="it-form-fields" disabled={busy}>
      <Choices legend={label('where')} name="place" value={place} onChange={value => schedule(() => setPlace(value))}
        options={[{ value: 'online', name: t('it.onlineConsultation') }, { value: 'home', name: label('atHome') }]} />
      {place === 'home' && <HomeAddress scope="lessons" title={label('address')} address={address} errors={errors} busy={busy}
        locationEnabled={locationEnabled} locationStatus={locationStatus} csrf={csrf}
        setAddress={value => { setAddress(value); if (['routeTooFar', 'routeTimeUnavailable'].includes(errors.preferred)) clear('preferred'); }}
        onSelection={fields => clear(...fields)} />}
      {outside && <div className="it-area-note" role="status">
        <strong>{t('it.areaTitle')}</strong><p>{label('areaText')}</p>
        <div><button type="button" onClick={() => schedule(() => setPlace('online'))}>{t('it.routeOnline')}</button>
          <button type="button" onClick={ask}>{t('lessons.ask')}</button></div>
      </div>}
      <Choices legend={label('length')} name="minutes" value={minutes} onChange={value => schedule(() => setMinutes(value))}
        options={LENGTHS.map(value => ({ value, name: label('hours' + value) }))} />
      <div>
        <BookingTime mode="lesson" method={place} lesson={{ minutes }} ready={ready} value={preferred} formatRevision={revision}
          validationKey={validationKey} reportValidity={setVerified} error={errors.preferred} busy={busy}
          onChange={value => { setPreferred(value); clear('preferred'); }} />
        {place === 'home' && errors.preferred === 'routeTooFar' && <button type="button" className="it-help-link it-route-online"
          onClick={() => schedule(() => setPlace('online'))}>{t('it.routeOnline')} →</button>}
      </div>

      <div className="it-fields lesson-group">
        <LanguageSelect label={t('lessons.target')} field="target" value={target} options={languages}
          onChange={value => { choosePair(source, value); clear('target'); }} />
        <LanguageSelect label={t('lessons.source')} field="source" value={source} options={languages}
          onChange={value => { choosePair(value, target); clear('target'); }} />
      </div>
      {(closed || errors.target) && <div className="it-area-note" role="status"><strong>{label('closedPair')}</strong>
        <div><button type="button" onClick={ask}>{t('lessons.ask')}</button></div></div>}

      <Choices legend={label('who')} name="who" value={who} onChange={changeWho}
        options={['me', 'child', 'family'].map(value => ({ value, name: label(value) }))} />
      {who !== 'family' ? <div className="lesson-person">
        {input('person-0-name', label(who === 'child' ? 'childName' : 'name'), rows[0].name, value => edit(0, 'name', value), { autoComplete: who === 'me' ? 'name' : 'off' })}
        {input('person-0-age', label('age'), rows[0].age, value => edit(0, 'age', digits(value)), age)}
        {level(rows[0], 0, label('levelLabel'))}
      </div> : <div className="lesson-family">
        {rows.map((person, i) => <fieldset className="lesson-member" key={i}>
          <legend>{t('lessonForm.member', { number: i + 1 })}</legend>
          {rows.length > MIN_FAMILY && <button type="button" className="lesson-remove" aria-label={t('lessonForm.remove', { number: i + 1 })}
            onClick={() => resize(list => list.filter((_, n) => n !== i))}>×</button>}
          <div className="lesson-person">
            {input(`person-${i}-name`, label('name'), person.name, value => edit(i, 'name', value), { autoComplete: 'off' })}
            {input(`person-${i}-age`, label('age'), person.age, value => edit(i, 'age', digits(value)), age)}
            {level(person, i, label('levelLabel'))}
          </div>
        </fieldset>)}
        {rows.length < MAX_FAMILY && <button type="button" className="lesson-add" onClick={add}>
          <svg aria-hidden="true" width="22" height="22" viewBox="0 0 22 22" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round"><circle cx="11" cy="11" r="10" /><path d="M11 6.5v9M6.5 11h9" /></svg>
          <span>{label('addMember')}</span><small>{label('familyLimit')}</small></button>}
      </div>}
      {errors.participants && <small className="it-input-error" role="alert">{message('participants')}</small>}

      <fieldset className="lesson-contact lesson-group">
        <legend>{label(who === 'me' ? 'contactMe' : who === 'child' ? 'contactChild' : 'contactFamily')}</legend>
        {who !== 'me' && <div className={who === 'child' ? 'it-fields' : undefined}>
          {input('contact_name', label('adultName'), contact, setContact, { autoComplete: 'name', name: 'contact_name' })}
          {who === 'child' && <LanguageSelect label={label('relation')} field="contact_relation" placeholder={label('choose')} value={relation}
            error={message('contact_relation')} onChange={value => { setRelation(value); clear('contact_relation'); }}
            options={RELATIONS.map(value => ({ value, name: label(value) }))} />}
        </div>}
        <PhoneField {...phone} error={errors.phone} onChange={(code, value) => { setPhone({ code, digits: value }); clear('phone'); }} />
        <RequestField label="Email" error={errors.email}>{account?.email ? <LockedEmail value={account.email} />
          : <input type="email" data-field="email" autoComplete="email" maxLength="254" required value={email}
            onChange={e => { setEmail(e.target.value); clear('email'); }} />}</RequestField>
      </fieldset>

      <label>{label('wishes')}<textarea name="wishes" rows="3" maxLength="1000" value={wishes} placeholder={label('wishesHint')}
        onChange={e => setWishes(e.target.value)} /></label>
      <div className="lesson-checks">
        {minor && <><label className="it-remember"><input type="checkbox" data-field="guardian_confirmed" checked={guardian} required
          aria-invalid={errors.guardian_confirmed ? true : undefined}
          onChange={e => { setGuardian(e.target.checked); clear('guardian_confirmed'); }} /><span>{label(who === 'family' ? 'groupConsent' : 'guardianConfirm')}</span></label>
        {errors.guardian_confirmed && <small className="it-input-error" role="alert">{t('it.validation.consent')}</small>}</>}
        <label className="it-remember"><input type="checkbox" checked={remember} onChange={e => setRemember(e.target.checked)} /><span>{label('remember')}</span></label>
      </div>
      <small className="it-cancellation-note">{t('cabinet.cancelPolicy')}</small>
    </fieldset>
    <button className="lesson-primary" disabled={busy || blockedTime || outside || closed}>{t('lessons.bookLesson')}</button>
  </form>;
}
