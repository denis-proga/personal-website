import {useEffect, useRef, useState} from 'react';
import {useTranslation} from 'react-i18next';
import './clientAuth.css';

// The same verification form serves the two existing account flows.
// It retains the user's draft and never stores a code in browser storage.
export default function ClientAuth({post, busy, onVerified, hint, cooldown=0, initialEmail='', lockedEmail=false,scope='lessons'}) {
  const {t,i18n}=useTranslation();
  const label=key=>t('clientAuth.'+key);
  const [email,setEmail]=useState(initialEmail);
  const [sent,setSent]=useState(false);
  const [digits,setDigits]=useState(Array(6).fill(''));
  const [nextSend,setNextSend]=useState(0);
  const [now,setNow]=useState(Date.now);
  const inputs=useRef([]);
  useEffect(()=>{
    if(!sent&&!cooldown)return;
    setNow(Date.now());
    const interval=setInterval(()=>setNow(Date.now()),500);
    return ()=>clearInterval(interval);
  },[sent,cooldown]);
  useEffect(()=>{if(sent)inputs.current[0]?.focus();},[sent]);
  const remaining=Math.max(0,Math.ceil((Math.max(nextSend,cooldown)-now)/1000));
  const code=digits.join('');
  const waitLabel=remaining>60?t('clientAuth.waitMinutes',{minutes:Math.ceil(remaining/60)}):t('clientAuth.resendIn',{seconds:remaining});
  function fillFrom(value,index){
    const cleaned=value.replace(/[^0-9]/g,'');
    if(cleaned.length>=6){
      setDigits(cleaned.slice(0,6).split(''));
      inputs.current[5]?.focus();
    }else{
      const updated=[...digits];updated[index]=cleaned.slice(-1);
      setDigits(updated);
      if(cleaned&&index<5)inputs.current[index+1]?.focus();
    }
  }
  async function send(){
    await post(scope+'/login/',{email:email.trim(),lang:i18n.resolvedLanguage},data=>{
      setDigits(Array(6).fill(''));
      setNow(Date.now());setNextSend(Date.now()+Math.max(60,data?.retryAfter||60)*1000);
      setSent(true);
      requestAnimationFrame(()=>inputs.current[0]?.focus());
    });
  }
  function submit(e){
    e.preventDefault();
    if(sent){if(code.length===6)return post(scope+'/verify/',{email:email.trim(),code},onVerified);}
    else if(!remaining)return send();
  }
  return <form className="dc-auth" onSubmit={submit}>
    {sent ? <>
      <div className="dc-auth-intro"><strong>{label('codeTitle')}</strong><p>{label('sentTo')} <b>{email.trim()}</b></p></div>
      <fieldset className="dc-auth-code-field">
        <legend>{label('codeLabel')}</legend>
        <div className="dc-auth-digits" onPaste={e=>{const value=e.clipboardData.getData('text').replace(/[^0-9]/g,'');if(value.length===6){e.preventDefault();fillFrom(value,0);}}}>
          {digits.map((digit,i)=><input key={i} ref={el=>inputs.current[i]=el} aria-label={t('clientAuth.digit',{number:i+1})}
            value={digit} inputMode="numeric" autoComplete={i===0?'one-time-code':'off'} type="text"
            pattern="[0-9]" required disabled={busy} onChange={e=>fillFrom(e.target.value,i)}
            onKeyDown={e=>{
              if(e.key==='Backspace'&&!digit&&i>0){e.preventDefault();inputs.current[i-1]?.focus();}
              if(e.key==='ArrowLeft'&&i>0){e.preventDefault();inputs.current[i-1]?.focus();}
              if(e.key==='ArrowRight'&&i<5){e.preventDefault();inputs.current[i+1]?.focus();}
            }}/>)}
        </div>
      </fieldset>
      <p className="dc-auth-note">{label('expiry')}</p>
      <button className="dc-auth-primary it-primary" disabled={busy||code.length!==6}>{label('verify')} →</button>
      <button className="dc-auth-secondary" type="button" disabled={busy||remaining>0} onClick={send}>
        {remaining>0?waitLabel:label('resend')}
      </button>
      {!lockedEmail&&<button type="button" className="dc-auth-link" disabled={busy} onClick={()=>{setSent(false);setDigits(Array(6).fill(''));setNextSend(0);}}>{label('changeEmail')}</button>}
    </>:<>
      <div className="dc-auth-intro"><strong>{label('title')}</strong><p>{hint||label('hint')}</p></div>
      <label>Email<input type="email" name="email" autoComplete="email" maxLength={254} required className={lockedEmail?"dc-locked-value":undefined} readOnly={lockedEmail} disabled={busy||lockedEmail} value={email} onChange={e=>setEmail(e.target.value)}/></label>
      <button className="dc-auth-primary it-primary" disabled={busy||remaining>0}>{remaining>0?waitLabel:label('send')+' →'}</button>
      <p className="dc-auth-note">{label('noPassword')}</p>
    </>}
  </form>;
}
