import { Link } from 'react-router-dom';
import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import apiClient from '../../api/client.js';
import resilientGet from '../../api/resilientGet';
import useReconnect from '../../hooks/useReconnect';
import { ThemeProvider } from '../../context/ThemeContext.jsx';
import { DocumentsIcon } from '../../components/Header/icons.jsx';
import './DocumentsPage.css';

const PdfPreview = lazy(() => import('./PdfPreview.jsx'));

function fileUrl(id) {
  return apiClient.getUri({ url: `documents/${id}/file/` });
}

function DocumentThumbnail({ item, onOpen }) {
  const { t } = useTranslation();
  const ref = useRef(null);
  const [near, setNear] = useState(false);
  const pdf = item.type === 'application/pdf';

  useEffect(() => {
    if (!pdf) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      setNear(true);
      observer.disconnect();
    }, { rootMargin: '100px' });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [pdf]);

  return (
    <button className="document-tile" ref={ref} type="button" onClick={event => onOpen(item, event.currentTarget)}>
      <span className="document-tile__preview" aria-hidden="true">
        {pdf ? (
          <>
            <span className="document-tile__placeholder"><DocumentsIcon /> PDF</span>
            {near && <Suspense fallback={null}><PdfPreview url={fileUrl(item.id)} thumbnail /></Suspense>}
          </>
        ) : <img alt="" src={fileUrl(item.id)} loading="lazy" decoding="async" />}
      </span>
      <span className="document-tile__title">{item.title || t('documents.title')}</span>
    </button>
  );
}

function DocumentViewer({ item, source, onClose }) {
  const { t } = useTranslation();
  const ref = useRef(null);
  const timer = useRef(null);
  const [closing, setClosing] = useState(false);
  const [zoom, setZoom] = useState(false);
  const [origin, setOrigin] = useState(null);
  const [error, setError] = useState(false);
  const [fileAttempt, setFileAttempt] = useState(0);
  const pdf = item.type === 'application/pdf';
  const url = fileUrl(item.id) + (fileAttempt ? '?retry=' + fileAttempt : '');

  useEffect(() => {
    const dialog = ref.current;
    const previousOverflow = document.body.style.overflow;
    const preview = source.querySelector('.document-tile__preview').getBoundingClientRect();
    setOrigin({
      '--document-from-x': `${(preview.left + preview.width / 2 - window.innerWidth / 2) * 0.3}px`,
      '--document-from-y': `${(preview.top + preview.height / 2 - window.innerHeight / 2) * 0.3 + 12}px`,
    });
    dialog.showModal();
    document.body.style.overflow = 'hidden';

    return () => {
      clearTimeout(timer.current);
      dialog.close();
      document.body.style.overflow = previousOverflow;
      source.focus({ preventScroll: true });
    };
  }, [source]);

  function close() {
    if (closing) return;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      onClose();
      return;
    }
    setClosing(true);
    timer.current = setTimeout(onClose, 160);
  }

  return (
    <dialog
      className={`document-viewer${closing ? ' document-viewer--closing' : ''}`}
      ref={ref}
      aria-label={item.title}
      style={origin}
      onCancel={event => { event.preventDefault(); close(); }}
      onClick={event => { if (event.target === event.currentTarget) close(); }}
    >
      <div className="document-viewer__tools">
        {pdf && <a className="document-viewer__external" href={url} target="_blank" rel="noopener noreferrer">{t('documents.open')}</a>}
        <button className="document-viewer__close" type="button" aria-label={t('documents.close')} onClick={close}>×</button>
      </div>
      <div
        className={`document-viewer__body${zoom ? ' document-viewer__body--zoom' : ''}`}
        onClick={event => { if (event.target === event.currentTarget) close(); }}
      >
        {pdf ? (
          <Suspense fallback={<p role="status">{t('documents.loading')}</p>}>
            <PdfPreview key={fileAttempt} url={url} loading={<p role="status">{t('documents.loading')}</p>} onError={() => setError(true)} />
          </Suspense>
        ) : (
          <button type="button" className="document-viewer__photo" aria-label={t(zoom ? 'documents.zoomOut' : 'documents.zoomIn')} onClick={() => setZoom(value => !value)}>
            <img key={fileAttempt} src={url} alt={item.title} onError={() => setError(true)} />
          </button>
        )}
        {error && <div className="document-viewer__error"><p role="status">{t('documents.error')}</p><button type="button" onClick={() => {setError(false); setFileAttempt(n => n + 1);}}>{t('documents.retry')}</button></div>}
      </div>
    </dialog>
  );
}

function DocumentsGallery() {
  const { t, i18n } = useTranslation();
  const language = i18n.resolvedLanguage || i18n.language;
  const [result, setResult] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const [selection, setSelection] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    resilientGet('documents/', { params: { lang: language }, signal: controller.signal }, data => {
        if (!Array.isArray(data)) throw new Error('Invalid document list');
        return data;
      }).then(data => {
        if (!controller.signal.aborted) setResult({ language, attempt, items: data });
      }).catch(() => { if (!controller.signal.aborted) setResult({ language, attempt, error: true }); });
    return () => controller.abort();
  }, [attempt, language]);

  const current = result?.language === language && result.attempt === attempt ? result : null;
  const items = current?.items ?? null;
  const error = current?.error;
  useReconnect(error, () => setAttempt(n => n + 1));

  function backToPortfolio() {
    try { sessionStorage.setItem('portfolio_skip_intro_once', 'true'); } catch { /* Optional. */ }
  }

  return (
    <main className="documents-page">
      <div className="documents-page__content">
        <Link className="documents-page__back" to="/" onClick={backToPortfolio} aria-label={t('documents.back')}>←</Link>
        <h1>{t('documents.title')}</h1>

        {error ? (
          <div className="documents-page__status">
            <p role="status">{t('documents.error')}</p>
            <button type="button" onClick={() => { setAttempt(value => value + 1); }}>{t('documents.retry')}</button>
          </div>
        ) : items === null ? (
          <p role="status" className="documents-page__status">{t('documents.loading')}</p>
        ) : items.length === 0 ? (
          <p className="documents-page__status">{t('documents.empty')}</p>
        ) : (
          <div className="documents-page__grid">
            {items.map(item => (
              <DocumentThumbnail key={item.id} item={item} onOpen={(file, source) => setSelection({ file, source })} />
            ))}
          </div>
        )}
      </div>
      {selection && <DocumentViewer item={selection.file} source={selection.source} onClose={() => setSelection(null)} />}
    </main>
  );
}

export default function DocumentsPage() {
  return <ThemeProvider><DocumentsGallery /></ThemeProvider>;
}
