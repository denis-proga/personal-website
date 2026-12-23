import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import PhoneField from './PhoneField';
import {formatPhone,validPhone,parseInternational} from './phone.mjs';
import {LockedEmail,RequestField,useRequestValidation} from './formValidation';

export default function CallbackForm({ account, draft, busy, send, back, polished, profileEnabled, serverErrors,clearServer }) {
  const {t,i18n}=useTranslation();
  const savedPhone=account.email?account.profile?.phone||'':'';
  const [phone,setPhone]=useState(savedPhone);
  const [email,setEmail]=useState(account.email||draft.email||'');
  const [phoneError,setPhoneError]=useState(false);
  const initialPhone=parseInternational(savedPhone);
  const [code,setCode]=useState(initialPhone?.code||'34'),[digits,setDigits]=useState(initialPhone?.digits||'');
  const [name,setName]=useState(draft.name|| (account.email?account.profile?.name||'':''));
  const [remember,setRemember]=useState(false);
  const dirty=useRef(new Set());
  useEffect(()=>{
    if(!account.email||!account.profile)return;
    if(!dirty.current.has('name'))setName(v=>v||account.profile.name||'');
    if(!dirty.current.has('phone')&&account.profile.phone){
      const parsed=parseInternational(account.profile.phone);
      if(parsed){setPhone(account.profile.phone);setCode(parsed.code);setDigits(parsed.digits);}
    }
  },[account.email,account.profile]);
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
    {polished ? <PhoneField code={code} digits={digits} onChange={(c,d)=>{dirty.current.add('phone');setCode(c);setDigits(d);clear('phone');clear('phone_local');}} error={errors.phone||errors.phone_local}/> : <>
      <label>{t('it.phone')}<input name="phone" type="tel" autoComplete="tel" maxLength="40" required value={phone}
        placeholder="+34 …" aria-invalid={phoneError} onChange={e=>{dirty.current.add('phone');setPhone(e.target.value);setPhoneError(false);}}/></label>
      {phoneError && <small className="it-input-error" role="alert">{t('it.invalidPhone')}</small>}
    </>}
    {field('email','Email',account.email?<LockedEmail value={account.email} submit/>:<input name="email" type="email" autoComplete="email" required maxLength="254"
      value={email} onChange={e=>setEmail(e.target.value)}/>)}
    {field('name',t('it.name'),<input name="name" autoComplete="name" required maxLength="100" value={name} onChange={e=>{dirty.current.add('name');setName(e.target.value);}}/>)}
    {profileEnabled&&<label className="it-remember"><input type="checkbox" name="rememberProfile" value="true" checked={remember} onChange={e=>setRemember(e.target.checked)}/><span>{t('cabinet.rememberContact')}</span></label>}
    </fieldset>
    <button className="it-primary" disabled={busy}>{t('it.send')} →</button>
    <button type="button" className="it-return-form" disabled={busy} onClick={back}>← {t('it.returnForm')}</button>
  </form>;
}
