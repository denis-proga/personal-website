import {useRef,useState} from 'react';
import {useTranslation} from 'react-i18next';
import './reviews.css';

const MIN=1,MAX=5,STEP=.5;
const clamp=n=>Math.max(MIN,Math.min(MAX,n));

// One slider-like control: click the left half of a star for x.5, the right half for x.
function StarPicker({value,disabled,onChange,t,locale}) {
  const box=useRef(null);
  const [hover,setHover]=useState(0);
  const shown=hover||value;
  const format=n=>new Intl.NumberFormat(locale,{maximumFractionDigits:1}).format(n);
  const at=event=>{
    const rect=box.current.getBoundingClientRect();
    return clamp(Math.ceil((event.clientX-rect.left)/rect.width*MAX/STEP)*STEP);
  };
  const keys={ArrowRight:v=>v+STEP,ArrowUp:v=>v+STEP,ArrowLeft:v=>v-STEP,ArrowDown:v=>v-STEP,Home:()=>MIN,End:()=>MAX};
  return <div className="dc-rate-row dc-half-rate" role="group" aria-label={t('reviews.rate')}>
    <div ref={box} className="dc-star-picker" role="slider" tabIndex={disabled?-1:0}
      aria-label={t('reviews.rate')} aria-disabled={disabled||undefined}
      aria-valuemin={MIN} aria-valuemax={MAX} aria-valuenow={value||undefined}
      aria-valuetext={value?t('reviews.starsValue',{value:format(value)}):t('reviews.rate0')}
      onClick={e=>{if(!disabled)onChange(at(e));}}
      onPointerMove={e=>{if(!disabled&&e.pointerType==='mouse')setHover(at(e));}}
      onPointerLeave={()=>setHover(0)}
      onKeyDown={e=>{
        const next=keys[e.key];
        if(disabled||!next)return;
        e.preventDefault();onChange(clamp(next(value||0)));
      }}>
      {[1,2,3,4,5].map(n=><span key={n} aria-hidden="true" className={n<=shown?'filled':n-STEP===shown?'half':''}>★</span>)}
    </div>
    <small aria-live="polite">{shown?format(shown)+' / 5 · '+t('reviews.rate'+Math.floor(shown)):t('reviews.rate0')}</small>
    <small className="dc-half-hint">{t('reviews.halfHint')}</small>
  </div>;
}

export default function ReviewForm({title, time, name, busy, onCancel, onSubmit}) {
  const {t,i18n}=useTranslation();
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
      <StarPicker value={rating} disabled={busy} onChange={setRating} t={t} locale={i18n.resolvedLanguage||'en'}/>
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
