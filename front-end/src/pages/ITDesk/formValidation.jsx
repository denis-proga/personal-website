import {cloneElement,useId,useState} from 'react';
import {useTranslation} from 'react-i18next';
import {validPreference} from './calendar.mjs';

export function LockedEmail({value,submit=false,...accessibility}) {
  return <><input type="email" className="dc-locked-value" autoComplete="off" disabled value={value}
    {...accessibility}/>{submit&&<input type="hidden" name="email" value={value}/>}</>;
}
export function RequestField({label,children,error}) {
  const id=useId();const {t}=useTranslation();
  return <label>{label}{cloneElement(children,{'aria-invalid':error?true:undefined,'aria-describedby':error?id:undefined})}
    {error&&<small id={id} role="alert" className="it-input-error">{t('it.validation.'+error)}</small>}
  </label>;
}
export function useRequestValidation(serverErrors={},clearServer=()=>{}) {
  const [local,setLocal]=useState({});
  const errors={...serverErrors,...local};
  function clear(field){setLocal(prev=>{if(!prev[field])return prev;const next={...prev};delete next[field];return next;});clearServer(field);}
  function validate(form,extra={}){
    const found={};
    for(const field of Array.from(form.elements)){
      if(!field.name||field.disabled||field.type==='hidden'||field.type==='radio'||field.name==='phone_local')continue;
      if(field.required&&!field.value.trim())found[field.name]='required';
      else if(field.validity.typeMismatch)found[field.name]=field.type==='email'?'email':'invalid';
      else if(field.maxLength>0&&field.value.length>field.maxLength)found[field.name]='tooLong';
    }
    Object.assign(found,extra);setLocal(found);
    if(Object.keys(found).length){
      const first=Object.keys(found)[0];
      const target=first==='preferred'?form.querySelector('.it-date-toggle'):first==='phone'?form.elements.namedItem('phone_local'):form.elements.namedItem(first);
      target?.focus?.();return false;
    }
    return true;
  }
  return {errors,clear,validate,setLocal};
}
export function timeError(value){return !value?'chooseTime':!validPreference(value)?'futureTime':null;}
