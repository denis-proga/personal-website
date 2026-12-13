import { useState } from 'react';
import { useTranslation } from 'react-i18next';

export default function InquiryForm({ services, initial, slots, contactLanguages, account, send, busy }) {
  const { t,i18n } = useTranslation();
  const [mode,setMode] = useState(initial.mode || 'advice');
  const locale = i18n.resolvedLanguage;
  const display = new Intl.DisplayNames([locale],{type:'language'});
  const dates = new Intl.DateTimeFormat(locale,{timeZone:'Europe/Madrid',dateStyle:'medium',timeStyle:'short'});
  const prompt = {visit:'promptVisit',remote:'promptRemote',project:'promptProject',advice:'promptAdvice'};
  return <form className="it-form" onSubmit={event => {
    event.preventDefault();
    send(Object.fromEntries(new FormData(event.currentTarget)));
  }}>
    <div className="it-fields">
      <label>{t('it.service')}<select name="service" defaultValue={initial.id || ''} required>
        <option value="" disabled>{t('it.choose')}</option>
        {services.map(s => <option key={s.id} value={s.id}>{s.title}</option>)}</select></label>
      <label>{t('it.mode')}<select name="mode" value={mode} onChange={e => setMode(e.target.value)}>
        {Object.keys(prompt).map(m => <option value={m} key={m}>{t('it.'+m)}</option>)}</select></label>
    </div>
    {mode==='visit' && <label>{t('it.city')}<input name="city" autoComplete="address-level2" maxLength="120" required /></label>}
    <label>{t('it.details')}<textarea name="details" placeholder={t('it.'+prompt[mode])} rows="3" maxLength="3000" required /></label>
    <div className="it-fields">
      <label>{t('it.name')}<input name="name" autoComplete="name" required maxLength="100" /></label>
      <label>Email<input name="email" type="email" required autoComplete="email" maxLength="254"
        defaultValue={account.email} readOnly={Boolean(account.email)} /></label>
    </div>
    <label>{t('it.lang')}<select name="language" required defaultValue={contactLanguages.includes(locale)?locale:contactLanguages[0]}>
      {contactLanguages.map(lang => <option key={lang} value={lang}>{display.of(lang)}</option>)}</select></label>
    <label>{t('it.preferred')}<input name="preferred" list="it-times" maxLength="160" /></label>
    <datalist id="it-times">{slots.map(s => <option key={s} value={dates.format(new Date(s))} />)}</datalist>
    <small>{t('it.note')}</small>
    <button className="it-primary" disabled={busy}>{t('it.send')} →</button>
  </form>;
}
