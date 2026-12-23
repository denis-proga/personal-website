import {useRef,useState} from 'react';
import LocationAutocomplete,{LocationAttribution,typedHouseNumber} from './LocationAutocomplete';
import { useTranslation } from 'react-i18next';
import { RequestField } from './formValidation';

export default function HomeAddress({ address, setAddress, errors={}, locationEnabled=false, csrf='', busy=false, onSelection }) {
  const { t,i18n } = useTranslation();
  const [manual,setManual]=useState(false);
  const [selection,setSelection]=useState(null);
  // Only provider-derived values from this draft are invalidated when an
  // upstream address part is edited; saved and manually entered values remain.
  const autoFields=useRef({});
  function changeField(field,value){
    if(field==='city'||field==='province')setSelection(null);
    const previous={...autoFields.current};
    const dependent=['city','province','street'].includes(field)?['street_number','postal_code']:
      field==='street_number'?['postal_code']:[];
    for(const key of [field,...dependent])delete autoFields.current[key];
    setAddress(prev=>{
      const next={...prev,[field]:value};
      for(const key of dependent){
        if(previous[key]&&prev[key]===previous[key])next[key]='';
      }
      return next;
    });
  }
  const chosen=selection?.city===address.city&&selection?.province===(address.province||'')?selection.token:'';
  const enabled=locationEnabled&&!manual&&!busy;
  const country=new Intl.DisplayNames([i18n.resolvedLanguage||'en'],{type:'region'}).of('ES');
  const selectCity=row=>{
    const province=row.province||(row.name===address.city?address.province||'':'');
    setSelection({city:row.name,province:row.province,token:row.cityToken});
    setAddress(previous=>({...previous,city:row.name,province}));
    onSelection?.(row.province?['city','province']:['city']);
  };
  const selectProvince=row=>{
    setSelection(null);
    setAddress(previous=>({...previous,province:row.name}));
    onSelection?.(['province']);
  };
  const selectAddress=(row,kind)=>{
    const fields={street:row.street||row.name};
    const number=row.streetNumber||(kind==='street'?typedHouseNumber(address.street||'',fields.street):'');
    if(number)fields.street_number=number;
    if(row.streetNumber)autoFields.current.street_number=row.streetNumber;
    if(row.postalCode){fields.postal_code=row.postalCode;autoFields.current.postal_code=row.postalCode;}
    if(row.province)fields.province=row.province;
    if(row.city)fields.city=row.city;
    // Do not infer a building number or postcode from a street centroid.
    // Previously typed house number/index remain editable and are preserved
    // if the selected result doesn't contain those fields.
    setAddress(previous=>({...previous,...fields}));
    onSelection?.(Object.keys(fields));
  };
  const lookup=(field,kind,select)=> <LocationAutocomplete name={field} kind={kind} country="ES" language="es"
    city={['street','number'].includes(kind)?address.city||'':''}
    province={kind!=='province'?address.province||'':''}
    cityToken={['street','number'].includes(kind)?chosen||'':''}
    street={kind==='number'?address.street||'':''}
    label={t('it.'+(field==='city'?'addressCity':field))} value={address[field]||''} required
    maxLength={field==='street_number'?20:field==='street'?160:120}
    autoComplete={field==='city'?'address-level2':field==='province'?'address-level1':field==='street'?'address-line1':'off'}
    error={errors[field]} enabled={enabled} csrf={csrf}
    onChange={value=>changeField(field,value)}
    onSelect={select}/>;

  const input = (field, maxLength, autoComplete, required=false) => (
    <RequestField key={field} label={t('it.'+(field==='city'?'addressCity':field))} error={errors[field]}><input name={field} maxLength={maxLength} autoComplete={autoComplete}
      required={required} value={address[field]||''}
      onChange={e=>changeField(field,e.target.value)}/></RequestField>
  );
  return <fieldset className="it-address">
    <legend>{t('it.visitAddress')}</legend>
    <label>{t('cabinet.country')}<input className="dc-locked-value" value={country} disabled/></label>
    {locationEnabled ? <>
      {lookup('city','city',selectCity)}
      <div className="it-fields">{lookup('province','province',selectProvince)}{input('postal_code',16,'postal-code')}</div>
    </> : <div className="it-fields">{input('city',120,'address-level2',true)}{input('province',120,'address-level1',true)}</div>}
    <div className="it-fields it-street-fields">{locationEnabled?lookup('street','street',row=>selectAddress(row,'street')):input('street',160,'address-line1',true)}{locationEnabled?lookup('street_number','number',row=>selectAddress(row,'number')):input('street_number',20,'off',true)}</div>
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
