import {useState} from 'react';
import LocationAutocomplete,{LocationAttribution} from './LocationAutocomplete';
import { useTranslation } from 'react-i18next';
import { RequestField } from './formValidation';

export default function HomeAddress({ address, setAddress, errors={}, locationEnabled=false, csrf='', busy=false, onSelection }) {
  const { t,i18n } = useTranslation();
  const [manual,setManual]=useState(false);
  const [selection,setSelection]=useState(null);
  const chosen=selection?.city===address.city&&selection?.province===(address.province||'')?selection.token:'';
  const enabled=locationEnabled&&!manual&&!busy;
  const country=new Intl.DisplayNames([i18n.resolvedLanguage||'en'],{type:'region'}).of('ES');
  const selectCity=row=>{
    const province=row.province||(row.name===address.city?address.province||'':'');
    setSelection({city:row.name,province:row.province,token:row.cityToken});
    setAddress(previous=>({...previous,city:row.name,province}));
    onSelection?.(row.province?['city','province']:['city']);
  };
  const lookup=(field,kind,select)=> <LocationAutocomplete name={field} kind={kind} country="ES" language="es"
    city={kind==='street'?address.city||'':''} province={kind==='street'?address.province||'':''} cityToken={kind==='street'?chosen||'':''}
    label={t('it.'+(field==='city'?'addressCity':field))} value={address[field]||''} required
    maxLength={field==='city'?120:160} autoComplete={field==='city'?'address-level2':'address-line1'}
    error={errors[field]} enabled={enabled} csrf={csrf}
    onChange={value=>{if(field==='city')setSelection(null);setAddress(prev=>({...prev,[field]:value}));}}
    onSelect={select}/>;

  const input = (field, maxLength, autoComplete, required=false) => (
    <RequestField key={field} label={t('it.'+(field==='city'?'addressCity':field))} error={errors[field]}><input name={field} maxLength={maxLength} autoComplete={autoComplete}
      required={required} value={address[field]||''}
      onChange={e=>setAddress(previous=>({...previous,[field]:e.target.value}))}/></RequestField>
  );
  return <fieldset className="it-address">
    <legend>{t('it.visitAddress')}</legend>
    <label>{t('cabinet.country')}<input value={country} readOnly/></label>
    {locationEnabled ? <>
      {lookup('city','city',selectCity)}
      <div className="it-fields">{input('province',120,'address-level1',true)}{input('postal_code',16,'postal-code')}</div>
    </> : <div className="it-fields">{input('city',120,'address-level2',true)}{input('province',120,'address-level1',true)}</div>}
    <div className="it-fields it-street-fields">{locationEnabled?lookup('street','street',row=>{
      setAddress(prev=>({...prev,street:row.name}));onSelection?.(['street']);
    }):input('street',160,'address-line1',true)}{input('street_number',20,'off',true)}</div>
    <div className={locationEnabled?'it-address-kind':'it-fields'}>
      {!locationEnabled&&input('postal_code',16,'postal-code')}
      <RequestField label={t('it.address_kind')} error={errors.address_kind}><select name="address_kind" required value={address.address_kind||''}
        onChange={e=>setAddress(prev=>({...prev,address_kind:e.target.value}))}>
        <option value="" disabled>{t('it.chooseBuilding')}</option>
        {['house','apartment','other'].map(kind=><option key={kind} value={kind}>{t('it.'+kind)}</option>)}
      </select></RequestField>
    </div>
    {['apartment','other'].includes(address.address_kind) && <>
      <div className="it-fields">{input('floor',20,'off')}{input('door',20,'off')}</div>
      <div className="it-fields">{input('block',30,'off')}{input('staircase',30,'off')}</div>
    </>}
    {input('address_extra',250,'address-line2')}
    {locationEnabled&&<>
      <button type="button" className="location-manual" onClick={()=>{setManual(v=>!v);setSelection(null);}}>
        {t(manual?'location.enable':'location.manual')}
      </button>
      {!manual&&<><small className="location-note">{t('location.privacy')}</small><LocationAttribution/></>}
    </>}
  </fieldset>;
}
