import {useState} from 'react';
import {useTranslation} from 'react-i18next';
import './reviews.css';

export default function ReviewForm({title, time, name, busy, onCancel, onSubmit}) {
  const {t}=useTranslation();
  const [rating,setRating]=useState(0);
  const [displayMode,setDisplayMode]=useState('name');
  const [displayName,setName]=useState(name?.slice(0,80)||'');
  const [text,setText]=useState('');
  const [consent,setConsent]=useState(false);
  const valid=rating>0&&text.trim()&&consent&&(displayMode==='anonymous'||displayName.trim());
  return <form className="cab-review-form dc-review-form" onSubmit={e=>{
    e.preventDefault();
    if(valid&&!busy)onSubmit({rating,displayMode,displayName:displayMode==='name'?displayName.trim():'',text:text.trim(),consent});
  }}>
    <div className="dc-review-meeting"><div><strong>{title}</strong>{time&&<small>{time}</small>}</div><span className="cab-status cab-status--done">✓ {t('reviews.completed')}</span></div>
    <fieldset className="dc-review-fieldset"><legend>{t('reviews.rate')}</legend>
      <div className="dc-rate-row" role="group" aria-label={t('reviews.rate')}>
        {[1,2,3,4,5].map(n=><button type="button" disabled={busy} key={n} className={n<=rating?'filled':''} aria-label={t('reviews.stars',{count:n})} aria-pressed={rating===n} onClick={()=>setRating(n)}>★</button>)}
        <small aria-live="polite">{t('reviews.rate'+rating)}</small>
      </div>
    </fieldset>
    <fieldset className="dc-review-fieldset"><legend>{t('reviews.publicName')}</legend>
      <div className="dc-name-options">
        {['name','anonymous'].map(mode=><label key={mode} className={displayMode===mode?'selected':''}><input type="radio" name="displayMode" value={mode} checked={displayMode===mode} disabled={busy} onChange={()=>setDisplayMode(mode)}/>{t('reviews.'+mode)}</label>)}
      </div>
      {displayMode==='name'&&<input aria-label={t('reviews.publicName')} value={displayName} onChange={e=>setName(e.target.value)} maxLength={80} required disabled={busy} autoComplete="off"/>}
    </fieldset>
    <label>{t('reviews.yourReview')}<textarea name="text" maxLength={1500} required disabled={busy} value={text} onChange={e=>setText(e.target.value)}/></label>
    <div className="dc-char-line"><small>{t('reviews.privacyHint')}</small><small>{text.length}/1500</small></div>
    <p className="dc-review-rules">{t('reviews.rules')}</p>
    <label className="dc-review-consent"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)} disabled={busy}/><span>{t('reviews.consent')}</span></label>
    <div className="cab-dialog-actions dc-review-submit"><button type="button" disabled={busy} onClick={onCancel}>{t('reviews.cancel')}</button><button className="cab-primary" disabled={busy||!valid}>{t('reviews.send')} →</button></div>
  </form>;
}
