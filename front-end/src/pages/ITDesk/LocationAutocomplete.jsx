import {useEffect,useId,useRef,useState} from 'react';
import {useTranslation} from 'react-i18next';
import api from '../../api/client';
import './location.css';

// Only explicit edits initiate a lookup. Prefill, focus, page load and opening
// a modal are free. The server independently enforces the supported countries.
export const LOCATION_COUNTRIES=['UA','ES','RU','DE','GB','US'];
const supportedLang=['ru','uk','es','de','en'];

export function LocationAttribution({sources=[]}){
  const {t}=useTranslation();
  const extra=[...new Set(sources.filter(s=>s&&!/openstreetmap/i.test(s)))];
  return <div className="location-attribution">
    <span>{t('location.powered')} <a href="https://www.geoapify.com/" target="_blank" rel="noopener noreferrer">Geoapify</a></span>
    <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">© OpenStreetMap contributors</a>
    {extra.map(source=><span key={source}>{source}</span>)}
  </div>;
}

function validResults(data,country){
  if(data?.status!=='ok'||!Array.isArray(data.results))throw new Error('Invalid location response');
  return data.results.slice(0,5).filter(row=>row&&row.country===country&&
    typeof row.name==='string'&&row.name.length>0&&row.name.length<=160&&
    ['province','region','city','cityToken','attribution'].every(k=>typeof row[k]==='string'&&row[k].length<1024));
}

export default function LocationAutocomplete({scope='it',kind='city',country='ES',language,city='',province='',cityToken='',
  name,label,value,required,maxLength,autoComplete,error,enabled,csrf,onChange,onSelect,disabled=false}){
  const {t,i18n}=useTranslation();
  const lang=supportedLang.includes(language)?language:supportedLang.includes(i18n.resolvedLanguage)?i18n.resolvedLanguage:'en';
  const uid=useId(),root=useRef(null),input=useRef(null),activeRequest=useRef(null),cooldown=useRef(0);
  const [query,setQuery]=useState(null),[focused,setFocused]=useState(false),[active,setActive]=useState(-1);
  const [snapshot,setSnapshot]=useState(null),[dismissed,setDismissed]=useState(false);
  const text=query?.trim()||'';
  const usable=enabled&&!disabled&&!!csrf&&LOCATION_COUNTRIES.includes(country)&&(kind!=='street'||!!city.trim());
  // A stale result cannot be displayed even between the render and effect.
  const key=usable&&focused&&!dismissed&&query===value&&text.length>=3?JSON.stringify([scope,kind,country,lang,city,province,cityToken,text]):'';
  const current=snapshot?.key===key?snapshot:null;
  const rows=current?.rows||[];
  const open=focused&&!dismissed&&!!key;
  const showResults=open&&current?.status==='ok'&&rows.length>0;
  useEffect(()=>{
    if(!key)return;
    const controller=new AbortController();
    activeRequest.current=controller;
    setActive(-1);
    setSnapshot({key,status:'loading',rows:[]});
    const timer=setTimeout(async()=>{
      if(Date.now()<cooldown.current){
        if(!controller.signal.aborted)setSnapshot({key,status:'unavailable',rows:[]});
        return;
      }
      try{
        const fields={q:text,kind,country,lang};
        if(kind==='street')Object.assign(fields,{city,province,cityToken});
        const data=(await api.post(scope+'/location-search/',new URLSearchParams(fields),{
          signal:controller.signal, timeout:9500, headers:{'X-CSRFToken':csrf},
        })).data;
        const results=validResults(data,country);
        if(!controller.signal.aborted)setSnapshot({key,status:'ok',rows:results});
      }catch(err){
        if(controller.signal.aborted)return;
        if(![400,403].includes(err.response?.status))cooldown.current=Date.now()+15000;
        setSnapshot({key,status:err.response?.status===429?'limited':'unavailable',rows:[]});
      }
    },500);
    return ()=>{clearTimeout(timer);controller.abort();};
  },[key,csrf]);
  useEffect(()=>{
    if(!usable){setQuery(null);setSnapshot(null);}
  },[usable]);
  function select(index){
    const row=rows[index];
    if(!row)return;
    activeRequest.current?.abort();
    setQuery(null);setDismissed(true);setActive(-1);setSnapshot(null);
    onSelect(row);
    input.current?.focus();
  }
  function keyboard(e){
    if(e.key==='Escape'){
      // In an open autocomplete, Escape closes only its suggestions, not the
      // native booking dialog. A second Escape can close the dialog normally.
      if(open){e.preventDefault();e.stopPropagation();setDismissed(true);}
      return;
    }
    if(!showResults)return;
    if(e.key==='ArrowDown'||e.key==='ArrowUp'){
      e.preventDefault();
      setActive(i=>i<0?(e.key==='ArrowDown'?0:rows.length-1):
        (i+(e.key==='ArrowDown'?1:-1)+rows.length)%rows.length);
    }else if(e.key==='Enter'&&active>=0){
      e.preventDefault();select(active);
    }
  }
  const countries=new Intl.DisplayNames([i18n.resolvedLanguage||'en'],{type:'region'});
  const subtitle=row=>[...new Set([kind==='street'?row.city:'',row.province,row.region,countries.of(row.country)].filter(Boolean))].join(' · ');
  return <div ref={root} className="location-field" onFocus={()=>setFocused(true)}
    onBlur={e=>{if(!root.current?.contains(e.relatedTarget)){setFocused(false);setActive(-1);setQuery(null);}}}>
    <label htmlFor={uid}>{label}</label>
    <div className="location-input">
      <input id={uid} ref={input} name={name} value={value||''} required={required} maxLength={maxLength}
        autoComplete={usable?'off':autoComplete} disabled={disabled}
        role={usable?'combobox':undefined} aria-autocomplete={usable?'list':undefined}
        aria-controls={showResults?uid+'-list':undefined} aria-expanded={usable?showResults:undefined}
        aria-activedescendant={showResults&&active>=0?uid+'-option-'+active:undefined}
        aria-invalid={error?true:undefined} aria-describedby={error?uid+'-error':undefined}
        onChange={e=>{onChange(e.target.value);setQuery(e.target.value);setActive(-1);setDismissed(false);}}
        onKeyDown={keyboard}/>
      {usable&&<span className="location-search-icon" aria-hidden="true"/>}
    </div>
    {showResults&&<div className="location-results">
      <div id={uid+'-list'} role="listbox" aria-label={t('location.suggestions')}>
        {rows.map((row,i)=><div id={uid+'-option-'+i} key={i} role="option" aria-selected={active===i}
          className="location-option" onPointerDown={e=>e.preventDefault()} onClick={()=>select(i)}
          onMouseEnter={()=>setActive(i)}>
          <span className="location-pin" aria-hidden="true"/>
          <span><strong>{row.name}</strong><small>{subtitle(row)}</small></span>
        </div>)}
      </div>
      <LocationAttribution sources={rows.map(row=>row.attribution)}/>
    </div>}
    {open&&!showResults&&<small className="location-message" role="status">{t('location.'+
      (!current||current.status==='loading'?'loading':current.status==='ok'?'empty':current.status==='limited'?'limited':'unavailable'))}</small>}
    {error&&<small id={uid+'-error'} role="alert" className="it-input-error">{t('it.validation.'+error)}</small>}
  </div>;
}
