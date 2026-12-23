import {useEffect,useState} from 'react';
import {useTranslation} from 'react-i18next';
import HomeAddress from '../ITDesk/HomeAddress';
import {RequestField} from '../ITDesk/formValidation';
import {parseInternational, validPhone, formatPhone} from '../ITDesk/phone.mjs';

export default function ClientProfileForm({profile,email,busy,errors={},save,clearAddress,draft,onDraft,scope}){
  const {t,i18n}=useTranslation();
  const locale=i18n.resolvedLanguage||'en';
  const names=new Intl.DisplayNames([locale],{type:'language'});
  const [name,setName]=useState(draft?.name??profile.name??'');
  const [phone,setPhone]=useState(draft?.phone??profile.phone??'');
  const [language,setLanguage]=useState(draft?.language??profile.language??'');
  const [remember,setRemember]=useState(draft?.remember??profile.saveAddress);
  const [address,setAddress]=useState({... (draft?.address??profile.address)});
  useEffect(()=>{
    // Draft is memory-only and may be restored after a session revalidation
    // for the same verified email. Nothing goes into browser storage.
    const changed=name!==(profile.name||'')||phone!==(profile.phone||'')||
      language!==(profile.language||'')||remember!==profile.saveAddress||
      JSON.stringify(address)!==JSON.stringify(profile.address);
    onDraft(changed?{name,phone,language,remember,address}:null);
  },[name,phone,language,remember,address,profile,onDraft]);
  const [phoneError,setPhoneError]=useState(false);
  const country=new Intl.DisplayNames([locale],{type:'region'}).of('ES');
  const submit=e=>{
    e.preventDefault();
    let normalized='';
    if(phone.trim()){
      const parsed=parseInternational(phone);
      if(!parsed||!validPhone(parsed.code,parsed.digits)){setPhoneError(true);return;}
      normalized='+'+parsed.code+' '+formatPhone(parsed.code,parsed.digits);
    }
    save({action:'save',name,phone:normalized,language,saveAddress:remember,
      ...(remember?address:{})});
  };
  return <form className="cab-profile" onSubmit={submit}>
    <fieldset disabled={busy} className="cab-settings cab-profile-panel">
      <legend>{t('cabinet.contactData')}</legend>
      <p className="cab-muted">{t('cabinet.profileHint')}</p>
      <div className="cab-profile-grid">
        <RequestField label={t('it.name')} error={errors.name}><input name="name" autoComplete="name" value={name} onChange={e=>setName(e.target.value)} maxLength={100}/></RequestField>
        <label>Email · {t('cabinet.emailVerified')}<input type="email" name="verifiedEmail" readOnly value={email}/></label>
        <RequestField label={t('it.phone')} error={phoneError?'phone':errors.phone}><input name="phone" type="tel" autoComplete="tel" maxLength={40} placeholder="+34 …" value={phone} onChange={e=>{setPhone(e.target.value);setPhoneError(false);}}/></RequestField>
        <label>{t('cabinet.contactLanguage')}<select name="language" value={language} onChange={e=>setLanguage(e.target.value)}>
          <option value="">{t('cabinet.siteLanguageDefault')}</option>
          {['ru','uk','es','en','de'].map(code=><option key={code} value={code}>{names.of(code)}</option>)}
        </select></label>
      </div>
      {scope==='lessons'&&<div className="cab-profile-actions"><button className="cab-primary" type="submit">{t('cabinet.saveProfile')}</button></div>}
    </fieldset>
    {scope==='it'&&<fieldset disabled={busy} className="cab-settings cab-profile-panel">
      <legend>{t('it.visitAddress')}</legend>
      <p className="cab-muted">{t('cabinet.addressPrivacy')}</p>
      <label className="cab-checkbox"><input type="checkbox" checked={remember} onChange={e=>setRemember(e.target.checked)}/>{t('cabinet.saveAddress')}</label>
      {remember&&<>
        <label>{t('cabinet.country')}<input value={country} readOnly/></label>
        <HomeAddress address={address} setAddress={setAddress} errors={errors}/>
      </>}
      <div className="cab-profile-actions">
        {profile.saveAddress&&<button type="button" className="cab-danger" onClick={clearAddress}>{t('cabinet.clearAddress')}</button>}
        <button className="cab-primary" type="submit">{t('cabinet.saveProfile')}</button>
      </div>
    </fieldset>}
    {scope==='it'&&<p className="cab-muted">{t('cabinet.autofillHint')}</p>}
  </form>;
}
