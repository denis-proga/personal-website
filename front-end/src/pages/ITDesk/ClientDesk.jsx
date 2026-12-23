import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import ClientAuth from '../../components/ClientAuth/ClientAuth';

export default function ClientDesk({ account, services, post, busy, refresh, cooldown }) {
  const {t,i18n} = useTranslation();
  const [cancelRef,setCancelRef] = useState(null);
  if (!account.email) return <ClientAuth post={post} busy={busy} onVerified={refresh} cooldown={cooldown} hint={t('it.accountHint')}/>;
  const dates = new Intl.DateTimeFormat(i18n.resolvedLanguage,{timeZone:'Europe/Madrid',dateStyle:'medium',timeStyle:'short'});
  return <div className="it-desk"><div className="it-account"><span>{account.email}</span>
    <button disabled={busy} onClick={()=>post('lessons/logout/',{},refresh)}>{t('lessons.logout')}</button></div>
    {!account.items.length && <p>{t('it.empty')}</p>}
    {account.items.map(i=><article key={i.ref}>
      <small>{t('it.'+i.status)} · #{i.ref.slice(0,8)}</small>
      <h3>{services.find(s=>s.id===i.service)?.title || t('it.'+i.mode)}</h3>
      <p>{i.details}</p>{i.reply && <blockquote>{i.reply}</blockquote>}
      {i.start && <p>{dates.format(new Date(i.start))} · Madrid · {i.duration} min</p>}
      {['new','contacted','confirmed'].includes(i.status) && (!i.start || Date.parse(i.start)>Date.now()) &&
        (cancelRef===i.ref ? <div className="it-actions"><button disabled={busy} onClick={()=>
          post('it/cancel/'+i.ref+'/',{},async()=>{setCancelRef(null);await refresh();})}>{t('it.confirmCancel')}</button>
          <button onClick={()=>setCancelRef(null)}>{t('lessons.close')}</button></div>
        : <button onClick={()=>setCancelRef(i.ref)}>{t('it.cancel')}</button>)}
      {i.status==='done' && !i.reviewed && <form className="it-form" onSubmit={e=>{
        e.preventDefault();post('it/review/'+i.ref+'/',new FormData(e.currentTarget),refresh);
      }}><label>{t('lessons.review')}<textarea name="text" maxLength="1500" required /></label><button disabled={busy}>{t('lessons.send')}</button></form>}
    </article>)}</div>;
}
