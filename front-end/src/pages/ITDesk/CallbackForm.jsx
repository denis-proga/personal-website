import { useState } from 'react';
import { useTranslation } from 'react-i18next';

export default function CallbackForm({ account, draft, busy, send, back }) {
  const {t,i18n}=useTranslation();
  const [phone,setPhone]=useState('');
  const [phoneError,setPhoneError]=useState(false);
  return <form className="it-form" onSubmit={event=>{
    event.preventDefault();
    const fields=Object.fromEntries(new FormData(event.currentTarget));
    const valid=/^\+?[0-9 ()\-.]+$/.test(phone.trim()) && /^\d{7,15}$/.test(phone.replace(/[^0-9]/g,''));
    if(!valid){setPhoneError(true);return;}
    send({...fields,mode:'callback',language:i18n.resolvedLanguage});
  }}>
    <p className="it-help-intro">{t('it.callbackIntro')}</p>
    <label>{t('it.details')}<textarea name="details" rows="3" maxLength="3000" required defaultValue={draft.details||''}/></label>
    <label>{t('it.phone')}<input name="phone" type="tel" autoComplete="tel" maxLength="40" required value={phone}
      placeholder="+34 …" aria-invalid={phoneError} onChange={e=>{setPhone(e.target.value);setPhoneError(false);}}/></label>
    {phoneError && <small className="it-input-error" role="alert">{t('it.invalidPhone')}</small>}
    <label>Email<input name="email" type="email" autoComplete="email" required maxLength="254"
      defaultValue={account.email||draft.email||''} readOnly={Boolean(account.email)}/></label>
    <label>{t('it.name')}<input name="name" autoComplete="name" required maxLength="100" defaultValue={draft.name||''}/></label>
    <button className="it-primary" disabled={busy}>{t('it.send')} →</button>
    <button type="button" className="it-return-form" disabled={busy} onClick={back}>← {t('it.returnForm')}</button>
  </form>;
}
