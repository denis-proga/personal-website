import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import HomeAddress from './HomeAddress';
import PreferredTime, {BookingTime} from './PreferredTime';
import { validPreference } from './calendar.mjs';
import { LockedEmail,RequestField,useRequestValidation,timeError } from './formValidation';
import {provinceProblem} from './serviceArea.mjs';

export default function InquiryForm({ services, initial, slots, contactLanguages, account, send, busy, advanced, polished, booking, routingEnabled, routingProvider, profileEnabled, locationEnabled, locationStatus, locationCsrf, ready, help,serverErrors,clearServer }) {
  const { t,i18n } = useTranslation();
  const [service,setService]=useState(String(initial.id||''));
  const [mode,setMode] = useState(initial.mode || 'advice');
  const [consultation,setConsultation] = useState('online');
  const [address,setAddress] = useState(()=>account.email&&account.profile?.saveAddress?{...account.profile.address}:{});
  const [name,setName]=useState(account.email?account.profile?.name||'':'');
  const [remember,setRemember]=useState(false);
  const dirty=useRef(new Set());
  useEffect(()=>{
    if(!account.email||!account.profile)return;
    if(!dirty.current.has('name'))setName(v=>v||account.profile.name||'');
    if(account.profile.saveAddress&&!dirty.current.has('address'))
      setAddress(v=>Object.values(v).some(Boolean)?v:{...account.profile.address});
  },[account.email,account.profile]);
  const [preferred,setPreferred] = useState(initial.preferred||'');
  const [formatRevision,setFormatRevision]=useState(0);
  const [verified,setVerified]=useState(null);
  const [email,setEmail]=useState(account.email||'');
  const locale = i18n.resolvedLanguage;
  const display = new Intl.DisplayNames([locale],{type:'language'});
  const dates = new Intl.DateTimeFormat(locale,{timeZone:'Europe/Madrid',dateStyle:'medium',timeStyle:'short'});
  const prompt = {visit:'promptVisit',remote:'promptRemote',project:'promptProject',advice:'promptAdvice'};
  const invalidTime = advanced && !!preferred && !validPreference(preferred);
  const {errors,clear,validate,setLocal}=useRequestValidation(serverErrors,clearServer);
  const method=['advice','project'].includes(mode)?consultation:'';
  const home=advanced&&(((mode==='advice'||booking&&mode==='project')&&consultation==='home') || (polished&&mode==='visit'));
  const validationKey=[formatRevision,mode,method,preferred].join('/');
  const verifiedTime=ready&&verified?.key===validationKey&&verified.valid&&!errors.preferred;
  const blockedTime=booking&&!!preferred&&!verifiedTime;
  const province=booking&&home?provinceProblem(address.province):'';
  const outside=province==='provinceNotServed';
  function continueOnline(){
    if(mode==='visit')setMode('remote');
    setConsultation('online');setFormatRevision(v=>v+1);setLocal({});clearServer?.();
  }
  const field=(name,label,child)=><RequestField error={polished?errors[name]:undefined} label={label}>{child}</RequestField>;
  return <form className="it-form" noValidate={polished} onChange={e=>{if(e.target.name){clear(e.target.name);if(e.target.name==='name')dirty.current.add('name');if(e.target.closest('.it-address'))dirty.current.add('address');}}} onSubmit={event => {
    event.preventDefault();
    if(blockedTime||outside)return;
    if(polished){const error=booking?(preferred?null:'chooseTime'):timeError(preferred);if(!validate(event.currentTarget,{...(province?{province}:{}),...(error?{preferred:error}:{})}))return;}
    else if(invalidTime)return;
    send(Object.fromEntries(new FormData(event.currentTarget)));
  }}>
    <fieldset className="it-form-fields" disabled={busy}>
    <div className="it-fields">
      {field('service',t('it.service'),<select name="service" value={service} onChange={e=>setService(e.target.value)} required>
        <option value="" disabled>{t('it.choose')}</option>
        {services.map(s => <option key={s.id} value={s.id}>{s.title}</option>)}</select>)}
      {field('mode',t('it.mode'),<select name="mode" value={mode} onChange={e=>{setMode(e.target.value);setFormatRevision(v=>v+1);setLocal({});clearServer?.();}}>
        {Object.keys(prompt).map(m => <option value={m} key={m}>{t('it.'+m)}</option>)}</select>)}
    </div>
    {advanced && (mode==='advice'||booking&&mode==='project') && <fieldset className="it-consultation-mode">
      <legend>{t(booking&&mode==='project'?'it.projectMethod':'it.consultationMode')}</legend>
      <div className="it-choice-row">
        {['online','home'].map(option=><label key={option} className="it-choice" data-active={consultation===option}>
          <input type="radio" name="consultation_mode" value={option} checked={consultation===option}
            onChange={()=>{setConsultation(option);setFormatRevision(v=>v+1);setLocal({});clearServer?.();}}/>
          <span>{t(option==='online'?'it.onlineConsultation':'it.homeConsultation')}</span>
        </label>)}
      </div>
    </fieldset>}
    {home && <HomeAddress address={address} setAddress={value=>{setAddress(value);if(['routeTooFar','routeTimeUnavailable'].includes(errors.preferred))clear('preferred');}} errors={polished?errors:{}} locationEnabled={locationEnabled} locationStatus={locationStatus} csrf={locationCsrf} busy={busy} onSelection={fields=>{dirty.current.add('address');fields.forEach(clear);}}/>}
    {outside && <div className="it-area-note" role="status">
      <strong>{t('it.areaTitle')}</strong><p>{t('it.areaText')}</p>
      <div><button type="button" onClick={continueOnline}>{t('it.routeOnline')}</button>
        <button type="button" onClick={e=>help(Object.fromEntries(new FormData(e.currentTarget.form)))}>{t('it.callback')}</button></div>
    </div>}
    {mode==='visit' && !polished && <label>{t('it.city')}<input name="city" autoComplete="address-level2" maxLength="120" required /></label>}
    {field('details',t('it.details'),<textarea name="details" placeholder={t('it.'+prompt[mode])} rows="3" maxLength="3000" required />)}
    <div className="it-fields">
      {field('name',t('it.name'),<input name="name" value={name} onChange={e=>setName(e.target.value)} autoComplete="name" required maxLength="100" />)}
      {field('email','Email',account.email?<LockedEmail value={account.email} submit/>:<input name="email" type="email" required autoComplete="email" maxLength="254"
        value={email} onChange={e=>setEmail(e.target.value)} />)}
    </div>
    {profileEnabled&&<label className="it-remember"><input type="checkbox" name="rememberProfile" value="true" checked={remember} onChange={e=>setRemember(e.target.checked)}/><span>{t(home?'cabinet.rememberVisit':'cabinet.rememberName')}</span></label>}
    {polished ? <input type="hidden" name="language" value={locale}/> : <label>{t('it.lang')}<select name="language" required defaultValue={contactLanguages.includes(locale)?locale:contactLanguages[0]}>
      {contactLanguages.map(lang => <option key={lang} value={lang}>{display.of(lang)}</option>)}</select></label>}
    <div className="it-time-section">
    {booking ? <BookingTime mode={mode} method={method} ready={ready} value={preferred} formatRevision={formatRevision} validationKey={validationKey} reportValidity={setVerified} onChange={value=>{setPreferred(value);clear('preferred');}} error={errors.preferred} busy={busy} routingEnabled={routingEnabled&&home} routingProvider={routingProvider}/> : advanced ? <PreferredTime slots={slots} value={preferred} onChange={value=>{setPreferred(value);clear('preferred');}} required={polished} error={errors.preferred}/> : <>
      <label>{t('it.preferred')}<input name="preferred" list="it-times" maxLength="160" /></label>
      <datalist id="it-times">{slots.map(s => <option key={s} value={dates.format(new Date(s))} />)}</datalist>
    </>}
    {home&&errors.preferred==='routeTooFar'&&<button type="button" className="it-help-link it-route-online" onClick={continueOnline}>{t('it.routeOnline')} →</button>}
    </div>
    {booking&&<small className="it-cancellation-note">{t('cabinet.cancelPolicy')}</small>}
    <div className="it-form-note"><small>{t(booking?'it.bookingNote':'it.note')}</small>
      {advanced && <button type="button" className="it-help-link" disabled={busy}
        onClick={e=>help(Object.fromEntries(new FormData(e.currentTarget.form)))}>{t('it.needHelp')} ↗</button>}</div>
    </fieldset>
    <button className="it-primary" disabled={busy || blockedTime || outside || (!polished && invalidTime)}>{t('it.send')} →</button>
  </form>;
}
