import {useEffect,useId,useRef,useState} from 'react';
import {useTranslation} from 'react-i18next';
import './buildingSelect.css';

const kinds=['house','apartment','other'];

// Keep a native named select for form data and validity, while the visible
// control uses the same palette and keyboard model as other page menus.
export default function BuildingSelect({value,onChange,error,disabled=false}){
  const {t}=useTranslation();
  const id=useId(),root=useRef(null),trigger=useRef(null);
  const [open,setOpen]=useState(false),[active,setActive]=useState(-1);
  function close(){setOpen(false);setActive(-1)}
  function show(index=kinds.indexOf(value)){setActive(index<0?0:index);setOpen(true)}
  // Hover is visual only (CSS). Layout/scroll can trigger mouse-enter even
  // with a stationary pointer; it must not overwrite Home/End/arrow focus.
  // Pointer clicks select the clicked option directly.
  function choose(kind){onChange(kind);close();trigger.current?.focus()}
  useEffect(()=>{
    if(!open)return;
    const outside=e=>{if(!root.current?.contains(e.target))close()};
    document.addEventListener('pointerdown',outside);
    document.addEventListener('focusin',outside);
    return ()=>{document.removeEventListener('pointerdown',outside);document.removeEventListener('focusin',outside)};
  },[open]);
  useEffect(()=>{if(disabled)close()},[disabled]);
  function keydown(e){
    switch(e.key){
      case 'ArrowDown':case 'ArrowUp':
        e.preventDefault();
        if(!open)show(kinds.indexOf(value)>=0?kinds.indexOf(value):e.key==='ArrowDown'?0:kinds.length-1);
        else setActive(i=>(i+(e.key==='ArrowDown'?1:-1)+kinds.length)%kinds.length);
        break;
      case 'Home':case 'End':
        if(open){e.preventDefault();setActive(e.key==='Home'?0:kinds.length-1)}
        break;
      case 'Enter':case ' ':
        e.preventDefault();if(open&&active>=0)choose(kinds[active]);else show();break;
      case 'Escape':
        if(open){e.preventDefault();e.stopPropagation();close()}break;
      case 'Tab':close();break;
      default:{
        if(e.key.length!==1||e.ctrlKey||e.altKey||e.metaKey)return;
        const i=kinds.findIndex(k=>t('it.'+k).toLocaleLowerCase().startsWith(e.key.toLocaleLowerCase()));
        if(i>=0){e.preventDefault();show(i)}
      }
    }
  }
  return <div className="building-select" ref={root}>
    <label id={id+'-label'} htmlFor={id+'-trigger'}>{t('it.address_kind')}</label>
    <div className="building-select-control">
      <select className="building-native" name="address_kind" required value={value||''} disabled={disabled}
        tabIndex={-1} aria-hidden="true" aria-invalid={error?true:undefined} onFocus={()=>trigger.current?.focus()}
        onInvalid={()=>trigger.current?.focus()} onChange={e=>onChange(e.target.value)}>
        <option value="" disabled>{t('it.chooseBuilding')}</option>
        {kinds.map(kind=><option key={kind} value={kind}>{t('it.'+kind)}</option>)}
      </select>
      <button id={id+'-trigger'} type="button" ref={trigger} className="building-trigger" role="combobox"
        data-empty={!value} aria-labelledby={id+'-label '+id+'-value'} aria-expanded={open}
        aria-controls={id+'-list'} aria-haspopup="listbox" aria-required="true"
        aria-invalid={error?true:undefined} aria-describedby={error?id+'-error':undefined}
        aria-activedescendant={open&&active>=0?id+'-'+kinds[active]:undefined}
        disabled={disabled} onClick={()=>open?close():show()} onKeyDown={keydown}>
        <span id={id+'-value'}>{t(value?'it.'+value:'it.chooseBuilding')}</span>
        <span className="building-caret" aria-hidden="true"/>
      </button>
      <div id={id+'-list'} className="building-options" role="listbox" aria-labelledby={id+'-label'} aria-hidden={!open} hidden={!open}>
        {kinds.map((kind,index)=><div id={id+'-'+kind} role="option" aria-selected={value===kind}
          className="building-option" data-active={active===index} key={kind}
          onPointerDown={e=>e.preventDefault()} onClick={()=>choose(kind)}>
          <span>{t('it.'+kind)}</span><span aria-hidden="true">{value===kind?'✓':''}</span>
        </div>)}
      </div>
    </div>
    {error&&<small id={id+'-error'} role="alert" className="it-input-error">{t('it.validation.'+error)}</small>}
  </div>;
}
