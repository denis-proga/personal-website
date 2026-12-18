import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { useTranslation } from 'react-i18next';
import ParchmentScroll from './components/ParchmentScroll';
import ResumeNav from './components/ResumeNav';
import Magnifier from './components/Magnifier';
import useReconnect from '../../hooks/useReconnect';
import { loadResume } from './resumeApi';
import './ResumePage.css';

const compactMedia = window.matchMedia('(pointer: coarse), (max-width: 700px)');
function subscribeCompact(listener) {
  compactMedia.addEventListener('change', listener);
  return () => compactMedia.removeEventListener('change', listener);
}
const compactSnapshot = () => compactMedia.matches;

function ResumeStatus({ status, onRetry }) {
  const { t } = useTranslation();

  return (
    <div className="resume-status">
      <p role="status">{t(`resume.${status}`)}</p>
      {(status === 'error' || status === 'unpublished') && (
        <button type="button" onClick={onRetry}>{t('resume.retry')}</button>
      )}
    </div>
  );
}

export default function ResumePage() {
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage || i18n.language;
  const compact = useSyncExternalStore(subscribeCompact, compactSnapshot);
  const zoomSourceRef = useRef(null);
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    const slow = setTimeout(() => setResult({ language, attempt, status: 'slow' }), 2500);

    loadResume(language, controller.signal).then(data => {
      if (!controller.signal.aborted) {
        setResult({ language, attempt, status: data ? 'ready' : 'unpublished', data });
      }
    }).catch(() => {
      if (!controller.signal.aborted) {
        setResult({ language, attempt, status: 'error' });
      }
    }).finally(() => clearTimeout(slow));

    return () => {
      clearTimeout(slow);
      controller.abort();
    };
  }, [language, attempt]);

  // A new language or retry gets its own request and never shows an old result.
  const current = result?.language === language && result.attempt === attempt ? result : null;
  const data = current?.data;
  useReconnect(current?.status === 'error', () => setAttempt(n => n + 1));

  return (
    <div className="resume-page">
      <div className="resume-zoom-source" ref={zoomSourceRef}>
        <div className="resume-bg" aria-hidden="true">
          <div className="resume-bg__hexgrid" />
          <div className="resume-bg__dust" />
        </div>

        <ResumeNav language={data?.language} />

        <main className="resume-content">
          {data
            ? <ParchmentScroll key={String(compact)} compact={compact} data={data} />
            : <ResumeStatus status={current?.status ?? 'loading'} onRetry={() => setAttempt(n => n + 1)} />}
        </main>
      </div>

      {data && !compact && <Magnifier sourceRef={zoomSourceRef} />}
    </div>
  );
}
