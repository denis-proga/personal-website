import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { resumeAsset } from '../resumeApi';
import './ResumeNav.css';

export default function ResumeNav({ language }) {
  const { t } = useTranslation();

  // Помечаем именно этот переход, чтобы главная не проигрывала интро заново.
  // Флаг одноразовый — App стирает его сразу после чтения.
  function handleBackClick() {
    try {
      sessionStorage.setItem('portfolio_skip_intro_once', 'true');
    } catch {
      /* приватный режим — интро просто проиграется, не критично */
    }
  }

  return (
    <nav className="resume-nav">
      <Link to="/" onClick={handleBackClick} aria-label={t('resume.backButton')} className="resume-nav__btn resume-nav__btn--back">
        <span className="resume-nav__circle">
          <svg className="resume-nav__icon" viewBox="0 0 24 24" fill="none">
            <path d="M15 5 L8 12 L15 19" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </span>
        <span className="resume-nav__label">{t('resume.backButton')}</span>
      </Link>

      {language && (
        <a
          href={resumeAsset('pdf', language)}
          className="resume-nav__btn resume-nav__btn--download"
          aria-label={t('resume.downloadButton')}
        >
          <span className="resume-nav__label">{t('resume.downloadButton')}</span>
          <span className="resume-nav__circle">
            <svg className="resume-nav__icon" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path d="M12 4 V15 M12 15 L7.5 10.5 M12 15 L16.5 10.5" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
              <path d="M5 19 H19" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
            </svg>
          </span>
        </a>
      )}
    </nav>
  );
}
