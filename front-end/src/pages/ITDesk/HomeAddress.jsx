import { useTranslation } from 'react-i18next';

export default function HomeAddress({ address, setAddress }) {
  const { t } = useTranslation();
  const input = (field, maxLength, autoComplete, required=false) => (
    <label key={field}>{t('it.'+(field==='city'?'addressCity':field))}<input name={field} maxLength={maxLength} autoComplete={autoComplete}
      required={required} value={address[field]||''}
      onChange={e=>setAddress(previous=>({...previous,[field]:e.target.value}))}/></label>
  );
  return <fieldset className="it-address">
    <legend>{t('it.visitAddress')}</legend>
    <div className="it-fields">{input('city',120,'address-level2',true)}{input('province',120,'address-level1',true)}</div>
    <div className="it-fields it-street-fields">{input('street',160,'address-line1',true)}{input('street_number',20,'off',true)}</div>
    <div className="it-fields">
      {input('postal_code',16,'postal-code')}
      <label>{t('it.address_kind')}<select name="address_kind" required value={address.address_kind||''}
        onChange={e=>setAddress(prev=>({...prev,address_kind:e.target.value}))}>
        <option value="" disabled>{t('it.chooseBuilding')}</option>
        {['house','apartment','other'].map(kind=><option key={kind} value={kind}>{t('it.'+kind)}</option>)}
      </select></label>
    </div>
    {['apartment','other'].includes(address.address_kind) && <>
      <div className="it-fields">{input('floor',20,'off')}{input('door',20,'off')}</div>
      <div className="it-fields">{input('block',30,'off')}{input('staircase',30,'off')}</div>
    </>}
    {input('address_extra',250,'address-line2')}
  </fieldset>;
}
