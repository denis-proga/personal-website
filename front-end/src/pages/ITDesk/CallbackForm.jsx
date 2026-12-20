import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import PhoneField from './PhoneField';
import {formatPhone,validPhone} from './phone.mjs';
import {RequestField,useRequestValidation} from './formValidation';

export default function CallbackForm({ account, draft, busy, send, back, polished, serverErrors,clearServer }) {
  const {t,i18n}=useTranslation();
  const [phone,setPhone]=useState('');
  const [email,setEmail]=useState(account.email||draft.email||'');
  const [phoneError,setPhoneError]=useState(false);
  const [code,setCode]=useState('34'),[digits,setDigits]=useState('');
  const {errors,clear,validate}=useRequestValidation(serverErrors,clearServer);
  const field=(name,label,child)=><RequestField label={label} error={polished?errors[name]:undefined}>{child}</RequestField>;
  return <form className="it-form" noValidate={polished} onChange={e=>{if(e.target.name)clear(e.target.name);}} onSubmit={event=>{
    event.preventDefault();
    const fields=Object.fromEntries(new FormData(event.currentTarget));
    if(polished){
      const error=!digits?'required':!validPhone(code,digits)?'phone':null;
      if(!validate(event.currentTarget,error?{phone:error}:{}))return;
      delete fields.phone_local;fields.phone=`+${code} ${formatPhone(code,digits)}`;
    }else{
      const valid=/^\+?[0-9 ()\-.]+$/.test(phone.trim()) && /^\d{7,15}$/.test(phone.replace(/[^0-9]/g,''));
      if(!valid){setPhoneError(true);return;}
    }
    send({...fields,mode:'callback',language:i18n.resolvedLanguage});
  }}>
    <fieldset className="it-form-fields" disabled={busy}>
    <p className="it-help-intro">{t('it.callbackIntro')}</p>
    {field('details',t('it.details'),<textarea name="details" rows="3" maxLength="3000" required defaultValue={draft.details||''}/>)}
    {polished ? <PhoneField code={code} digits={digits} onChange={(c,d)=>{setCode(c);setDigits(d);clear('phone');clear('phone_local');}} error={errors.phone||errors.phone_local}/> : <>
      <label>{t('it.phone')}<input name="phone" type="tel" autoComplete="tel" maxLength="40" required value={phone}
        placeholder="+34 …" aria-invalid={phoneError} onChange={e=>{setPhone(e.target.value);setPhoneError(false);}}/></label>
      {phoneError && <small className="it-input-error" role="alert">{t('it.invalidPhone')}</small>}
    </>}
    {field('email','Email',<input name="email" type="email" autoComplete="email" required maxLength="254"
      value={account.email||email} onChange={e=>setEmail(e.target.value)} readOnly={Boolean(account.email)}/>)}
    {field('name',t('it.name'),<input name="name" autoComplete="name" required maxLength="100" defaultValue={draft.name||''}/>)}
    </fieldset>
    <button className="it-primary" disabled={busy}>{t('it.send')} →</button>
    <button type="button" className="it-return-form" disabled={busy} onClick={back}>← {t('it.returnForm')}</button>
  </form>;
}
