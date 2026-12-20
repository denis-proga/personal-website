import {useEffect,useId,useRef,useState} from 'react';
import {useTranslation} from 'react-i18next';
import {orderedCodes,formatPhone,parseInternational} from './phone.mjs';

export default function PhoneField({code,digits,onChange,error}) {
  const {t}=useTranslation();
  const [open,setOpen]=useState(false),[query,setQuery]=useState('');
  const root=useRef(null),trigger=useRef(null),search=useRef(null),input=useRef(null);
  const menuId=useId(),phoneId=useId(),errorId=useId();
  useEffect(()=>{
    if(!open)return;
    search.current?.focus();
    const outside=e=>{if(!root.current?.contains(e.target))setOpen(false);};
    document.addEventListener('pointerdown',outside);
    document.addEventListener('focusin',outside);
    return ()=>{document.removeEventListener('pointerdown',outside);document.removeEventListener('focusin',outside);};
  },[open]);
  const filtered=orderedCodes.filter(c=>c.startsWith(query.replace(/\D/g,'')));
  function choose(c){onChange(c,digits);setOpen(false);input.current?.focus();}
  function update(text,paste=false){
    const parsed=(paste||text.trim().startsWith('+'))?parseInternational(text):null;
    if(parsed){onChange(parsed.code,parsed.digits.slice(0,30));return;}
    // Never reinterpret an unrecognized international paste as a local number.
    if(text.trim().startsWith('+')||(paste&&text.trim().startsWith('00'))){onChange('',text.replace(/\D/g,'').slice(0,30));return;}
    onChange(code,text.replace(/\D/g,'').slice(0,30));
  }
  return <div className="it-phone-field">
    <label htmlFor={phoneId}>{t('it.phone')}</label>
    <div className="it-phone-row" ref={root} onKeyDown={event=>{if(open&&event.key==='Escape'){event.preventDefault();event.stopPropagation();setOpen(false);trigger.current?.focus();}}}>
      <button type="button" className="it-phone-prefix" ref={trigger} aria-label={code?`${t('it.countryCode')}: +${code}`:t('it.countryCode')}
        aria-expanded={open} aria-invalid={!code&&error?true:undefined} aria-controls={menuId} onClick={()=>{setQuery('');setOpen(v=>!v);}}>+{code}<span aria-hidden="true">⌄</span></button>
      <input id={phoneId} ref={input} name="phone_local" type="tel" inputMode="tel" autoComplete="tel-national" required
        aria-invalid={error?true:undefined} aria-describedby={error?errorId:undefined} value={formatPhone(code,digits)}
        placeholder={code==='34'?'600 000 000':code==='380'?'00 000 00 00':t('it.phonePlaceholder')}
        onChange={e=>update(e.target.value)}
        onPaste={e=>{const text=e.clipboardData.getData('text');if(/^(?:\+|00)/.test(text.trim())){e.preventDefault();update(text,true);}}}/>
      {open && <div id={menuId} className="it-phone-menu" role="group" aria-label={t('it.countryCode')}>
        <input ref={search} type="search" inputMode="numeric" value={query} aria-label={t('it.findCode')} placeholder={t('it.findCode')}
          onChange={e=>setQuery(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();if(filtered.length===1)choose(filtered[0]);}}}/>
        <div className="it-phone-options">{filtered.map(c=><button type="button" key={c} aria-pressed={c===code} onClick={()=>choose(c)}>+{c}{c===code&&<span aria-hidden="true">✓</span>}</button>)}
        {!filtered.length&&<small>{t('it.noCode')}</small>}</div>
      </div>}
    </div>
    {error&&<small id={errorId} className="it-input-error" role="alert">{t('it.validation.'+error)}</small>}
  </div>;
}
