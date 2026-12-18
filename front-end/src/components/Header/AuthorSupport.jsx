import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import resilientGet from '../../api/resilientGet';
import useReconnect from '../../hooks/useReconnect';
import './AuthorSupport.css';

function Heart() {
  return <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.7" strokeLinejoin="round" aria-hidden="true">
    <path d="M12 21 3.8 13C-2 7.2 5.9-.9 12 6c6.1-6.9 14 1.2 8.2 7Z" />
  </svg>;
}

function CopyDetails({ title, name, value, label }) {
  const { t } = useTranslation();
  const [feedback, setFeedback] = useState('');
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setFeedback(t('support.copied'));
    } catch {
      setFeedback(t('support.manual'));
    }
  }
  return <section className="support-method">
    <div><h3>{title}</h3>{name && <p>{name}</p>}<code>{value}</code></div>
    <button type="button" onClick={copy}>{label}</button>
    {feedback && <small role="status">{feedback}</small>}
  </section>;
}

export default function AuthorSupport({ language, closeMenu, burgerRef }) {
  const { t } = useTranslation();
  const [result, setResult] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const dialog = useRef(null);
  const trigger = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    resilientGet('support/', { params: { lang: language }, signal: controller.signal }, data => {
      if (!data || typeof data !== 'object' || Array.isArray(data)) throw new Error('Invalid support response');
      return data;
    }).then(data => { if (!controller.signal.aborted) setResult({ language, attempt, data }); })
      .catch(() => { if (!controller.signal.aborted) setResult({ language, attempt, error: true }); });
    return () => controller.abort();
  }, [language, attempt]);

  const current = result?.language === language && result.attempt === attempt ? result : null;
  const data = current?.data;
  useReconnect(current?.error, () => setAttempt(n => n + 1));
  // An explicit successful empty response means the author disabled support.
  // An outage is not an instruction to hide the feature.
  if (data && !data.phone && !data.iban) return null;
  function open() {
    closeMenu();
    dialog.current.showModal();
  }
  function restoreFocus() {
    const target = window.matchMedia('(max-width: 900px)').matches ? burgerRef.current : trigger.current;
    target?.focus({ preventScroll: true });
  }
  return <>
    <button ref={trigger} type="button" className="support-trigger" aria-haspopup="dialog"
      aria-label={t('support.title')} title={t('support.title')} onClick={open}>
      <Heart /><span>{t('support.title')}</span>
    </button>
    {createPortal(<dialog ref={dialog} className="support-dialog" aria-labelledby="support-title"
      onClose={restoreFocus} onClick={e => { if (e.target === e.currentTarget) dialog.current.close(); }}>
      <div className="support-panel">
        <header><Heart /><h2 id="support-title">{t('support.title')}</h2>
          <button type="button" autoFocus aria-label={t('support.close')} onClick={() => dialog.current.close()}>×</button>
        </header>
        {!data && <div role="status"><p>{t(current?.error ? 'connection.unavailable' : 'connection.connecting')}</p>
          {current?.error && <button type="button" onClick={() => setAttempt(n => n + 1)}>{t('documents.retry')}</button>}
        </div>}
        {data?.message && <p className="support-message">{data.message}</p>}
        {data?.phone && <CopyDetails title="Bizum" value={data.phone} label={t('support.phone')} />}
        {data?.iban && <CopyDetails title={t('support.bank')} name={data.beneficiary} value={data.iban} label={t('support.iban')} />}
      </div>
    </dialog>, document.body)}
  </>;
}
