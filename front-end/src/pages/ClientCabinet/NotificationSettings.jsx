import {useState} from 'react';
import {useTranslation} from 'react-i18next';

function Setting({title,description,checked,change,disabled}) {
  return <label className="cab-mail-setting">
    <span><strong>{title}</strong><small>{description}</small></span>
    <input type="checkbox" className="cab-toggle" checked={checked} onChange={e=>change(e.target.checked)} disabled={disabled}/>
  </label>;
}

export default function NotificationSettings({scope,email,settings,subscribed,busy,save,draftData,onDraft}) {
  const {t}=useTranslation();
  const [draft,setDraft]=useState(()=>draftData||({reminder:settings.reminder,review:settings.review,important:settings.important??true,reply:settings.reply??false,newsletter:subscribed}));
  const change=(key,value)=>{const next={...draft,[key]:value};setDraft(next);onDraft(next);};
  const submit=e=>{
    e.preventDefault();
    const fields={reminder:String(draft.reminder),review:String(draft.review)};
    if(typeof settings.important==='boolean'&&typeof settings.reply==='boolean'){fields.important=String(draft.important??settings.important);fields.reply=String(draft.reply??settings.reply);}
    if(scope==='lessons')fields.newsletter=String(draft.newsletter);
    save(fields);
  };
  return <form className="cab-mail-preferences" onSubmit={submit}>
    <section className="cab-mail-panel cab-mail-recipient">
      <div><small>{t('notifications.recipient')}</small><strong>{email}</strong></div>
      <span className="cab-mail-verified">✓ {t('cabinet.emailVerified')}</span>
    </section>
    {!settings.enabled&&<p className="cab-mail-paused" role="status">{t('notifications.paused')}</p>}
    <section className="cab-mail-panel">
      <div className="cab-mail-heading"><span aria-hidden="true">✉</span><div><h3>{t('notifications.service')}</h3><p>{t('notifications.serviceHint')}</p></div></div>
      <div className="cab-mail-setting"><span><strong>{t('notifications.security')}</strong><small>{t('notifications.securityHint')}</small></span><span className="cab-mail-always">{t('notifications.always')}</span></div>
      <div className="cab-mail-setting"><span><strong>{t(typeof settings.important==='boolean'?'notifications.initialBooking':'notifications.booking')}</strong><small>{t(typeof settings.important==='boolean'?'notifications.initialBookingHint':'notifications.bookingHint')}</small></span><span className="cab-mail-always">{t('notifications.always')}</span></div>
      {typeof settings.important==='boolean'&&<Setting title={t('notifications.important')} description={t('notifications.importantHint')} checked={draft.important??settings.important} change={value=>change('important',value)} disabled={busy}/>}
    </section>
    <section className="cab-mail-panel">
      <div className="cab-mail-heading"><span aria-hidden="true">◷</span><h3>{t('notifications.optional')}</h3></div>
      {typeof settings.reply==='boolean'&&scope==='it'&&<Setting title={t('notifications.reply')} description={t('notifications.replyHint')} checked={draft.reply??settings.reply} change={value=>change('reply',value)} disabled={busy}/>}
      <Setting title={t('notifications.reminder',{hours:settings.reminderHours})}
        description={t('notifications.reminderHint')+(!settings.remindersEnabled?' '+t('notifications.reminderPaused'):'')}
        checked={draft.reminder} change={value=>change('reminder',value)} disabled={busy}/>
      <Setting title={t('notifications.review')} description={t('notifications.reviewHint')}
        checked={draft.review} change={value=>change('review',value)} disabled={busy}/>
      {scope==='lessons'&&<Setting title={t('notifications.news')} description={t('notifications.newsHint')}
        checked={draft.newsletter} change={value=>change('newsletter',value)} disabled={busy}/>}
    </section>
    <div className="cab-profile-actions"><button type="submit" className="cab-primary" disabled={busy}>{t('notifications.save')}</button></div>
  </form>;
}
