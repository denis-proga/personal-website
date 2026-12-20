import { Link } from 'react-router-dom';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useTheme } from '../../context/ThemeContext.jsx';
import Logo from '../Logo/Logo.jsx';
import {
  GithubIcon,
  TelegramIcon,
  InstagramIcon,
  WhatsappIcon,
  FacebookIcon,
  YoutubeIcon,
  MailIcon,
  ResumeIcon,
  DocumentsIcon,
} from './icons.jsx';
import AuthorSupport from './AuthorSupport';
import './Header.css';

// Фирменная эмблема — компонент Logo (src/components/Logo/Logo.jsx),
// тот же SVG используется как favicon (public/favicon.svg).

const EMAIL = 'peresunkodenis10@gmail.com';

// brand — фирменный цвет сервиса. Уезжает в CSS-переменную --brand,
// оттуда его берут и цвет контура, и свечение при наведении.
// У GitHub brand не задан намеренно: его цвет зависит от темы, а инлайновый
// стиль перебил бы любое CSS-правило, поэтому он живёт только в Header.css.
const SOCIAL_LINKS = [
  { key: 'github', href: 'https://github.com/denis-proga', Icon: GithubIcon, label: 'GitHub', brand: null },
  { key: 'youtube', href: 'https://youtube.com/@denis.codes.proga_web', Icon: YoutubeIcon, label: 'YouTube', brand: '#ff0000' },
  { key: 'telegram', href: 'https://t.me/Denchik_2016', Icon: TelegramIcon, label: 'Telegram', brand: '#229ed9' },
  { key: 'instagram', href: 'https://www.instagram.com/denis.codes/', Icon: InstagramIcon, label: 'Instagram', brand: '#e1306c' },
  { key: 'whatsapp', href: 'https://wa.me/34631719495', Icon: WhatsappIcon, label: 'WhatsApp', brand: '#25d366' },
  { key: 'facebook', href: 'https://www.facebook.com/share/1CzeJNwmxq/?mibextid=wwXIfr', Icon: FacebookIcon, label: 'Facebook', brand: '#1877f2' },
];

const LANGUAGES = [
  { code: 'ru', label: 'RU' },
  { code: 'uk', label: 'UA' },
  { code: 'en', label: 'EN' },
  { code: 'es', label: 'ES' },
  { code: 'de', label: 'DE' },
];

const TIME_ZONE = 'Europe/Madrid';
// Match the header's exit transition. Do not discard menu state during a
// temporary scroll/layout correction while the header is moving offscreen.
const HEADER_EXIT_MS = 450;

function isFirstFloorVisible(about) {
  return window.scrollY <= 1 || about.getBoundingClientRect().bottom > window.innerHeight * 0.9;
}

function formatLocalTime() {
  return new Intl.DateTimeFormat('ru-RU', {
    hour: '2-digit',
    minute: '2-digit',
    timeZone: TIME_ZONE,
  }).format(new Date());
}

function Header() {
  const { t, i18n } = useTranslation();
  const { theme, toggleTheme } = useTheme();
  const burgerRef = useRef(null);
  const langRef = useRef(null);
  const [langOpen, setLangOpen] = useState(false);
  const [visible, setVisible] = useState(true);
  const [menuOpen, setMenuOpen] = useState(false);
  const [clock, setClock] = useState(formatLocalTime);

  // The header belongs to the first floor. Measure the unpinned first
  // section, not the next GSAP-pinned section: during a resize/refresh the
  // latter can temporarily report a top of zero and close both menus even
  // though the visitor is still at the top of the page.
  useEffect(() => {
    const about = document.getElementById('about');
    if (!about) return undefined;
    let frame = 0;

    function updateVisibility() {
      frame = 0;
      setVisible(isFirstFloorVisible(about));
    }

    function scheduleVisibility() {
      if (!frame) frame = requestAnimationFrame(updateVisibility);
    }

    window.addEventListener('scroll', scheduleVisibility, { passive: true });
    window.addEventListener('resize', scheduleVisibility, { passive: true });
    updateVisibility();
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener('scroll', scheduleVisibility);
      window.removeEventListener('resize', scheduleVisibility);
    };
  }, []);

  // Часы тикают раз в полминуты — минутной точности достаточно,
  // а лишние ререндеры хедеру ни к чему
  useEffect(() => {
    const timer = setInterval(() => setClock(formatLocalTime()), 30000);
    return () => clearInterval(timer);
  }, []);

  // Only discard the menus after a sustained exit. A browser can briefly
  // scroll during a viewport resize, guide collapse or focus adjustment.
  // A return to the first floor cancels the pending close; recheck the
  // actual position as well, in case the next scroll frame has not run yet.
  useEffect(() => {
    if (visible) return undefined;
    const timer = window.setTimeout(() => {
      const about = document.getElementById('about');
      if (about && !isFirstFloorVisible(about)) {
        setLangOpen(false);
        setMenuOpen(false);
      }
    }, HEADER_EXIT_MS);
    return () => window.clearTimeout(timer);
  }, [visible]);

  // Закрываем только список языков по клику вне переключателя.
  useEffect(() => {
    if (!langOpen) return;

    function handleOutsideClick(event) {
      if (langRef.current && !langRef.current.contains(event.target)) {
        setLangOpen(false);
      }
    }

    document.addEventListener('click', handleOutsideClick, true);
    return () => document.removeEventListener('click', handleOutsideClick, true);
  }, [langOpen]);

  // Открываем веб-Gmail с уже подставленным получателем. Это работает даже
  // там, где почтовый клиент в системе не настроен и mailto: ничего не даёт.
  const handleComposeEmail = (e) => {
    e.preventDefault();
    window.open(
      `https://mail.google.com/mail/?view=cm&fs=1&to=${EMAIL}`,
      '_blank',
      'noreferrer'
    );
  };

  const handleLangSelect = (code) => {
    i18n.changeLanguage(code);
    setLangOpen(false);
    setMenuOpen(false);
  };

  return (
    <header
      className={`site-header ${visible ? '' : 'site-header--hidden'} ${
        menuOpen ? 'site-header--menu-open' : ''
      }`}
    >
      <div className="site-header__identity">
        {/* Финальная эмблема — тот же SVG используется как фавикон */}
        <Logo size={44} className="site-header__logo" />

        <div className="site-header__text">
          <span className="site-header__name">{t('header.name', 'Denys Perez')}</span>
          <span className="site-header__title">{t('header.title')}</span>
          <span className="site-header__tagline">{t('header.tagline')}</span>
        </div>
      </div>

      {/* Центр: живой статус вместо пустоты. Точка пульсирует, часы идут
          по реальному времени — сразу видно, что сайт "живой". */}
      <div className="site-header__status">
        <span className="site-header__status-dot" aria-hidden="true" />
        <span className="site-header__status-text">
          {t('header.availability', 'Открыт к предложениям')}
        </span>
        <span className="site-header__status-sep" aria-hidden="true" />
        <span className="site-header__status-clock">
          {t('header.location', 'Sabadell')} · {clock}
        </span>
      </div>

      {/* Бургер виден только на узких экранах (см. Header.css): на телефоне
          восемь иконок, переключатель языка и тема в одну строку не влезают
          физически, поэтому там весь правый блок уходит в выпадающую панель. */}
      <button
        type="button"
        ref={burgerRef}
        className="site-header__burger"
        onClick={() => setMenuOpen((o) => !o)}
        aria-expanded={menuOpen}
        aria-label={menuOpen ? 'Закрыть меню' : 'Открыть меню'}
      >
        <span className="site-header__burger-line" />
        <span className="site-header__burger-line" />
        <span className="site-header__burger-line" />
      </button>

      <div className={`site-header__actions ${menuOpen ? 'site-header__actions--open' : ''}`}>
        {/* Статус дублируется внутри меню: в шапке на телефоне для него
            нет места, а работодателю это первое, что стоит увидеть */}
        <div className="site-header__status site-header__status--mobile">
          <span className="site-header__status-dot" aria-hidden="true" />
          <span>{t('header.availability', 'Открыт к предложениям')}</span>
        </div>

        {/* Соцсети — одна смысловая группа, отделена от кнопок-действий */}
        <nav className="site-header__socials">
          {SOCIAL_LINKS.map(({ key, href, Icon, label, brand }) => (
            <a
              key={key}
              href={href}
              target="_blank"
              rel="noreferrer"
              className="site-header__icon-link"
              aria-label={label}
              data-tooltip={label}
              data-brand={key}
              style={brand ? { '--brand': brand } : undefined}
            >
              <Icon className="site-header__icon" aria-hidden="true" />
            </a>
          ))}

          {/* href="mailto:" оставлен как запасной путь: если всплывающие окна
              заблокированы, браузер откроет почтовый клиент по умолчанию. */}
          <a
            href={`mailto:${EMAIL}`}
            onClick={handleComposeEmail}
            className="site-header__icon-link"
            data-tooltip="Gmail"
            data-brand="gmail"
            style={{ '--brand': '#ea4335' }}
          >
            <MailIcon className="site-header__icon" />
          </a>
        </nav>

        <span className="site-header__divider" aria-hidden="true" />

        {/* Действия: резюме, язык, тема */}
        <div className="site-header__tools">
          <div className="site-header__portfolio-links">
            <AuthorSupport key={i18n.language} language={i18n.language} burgerRef={burgerRef}
              closeMenu={() => { setMenuOpen(false); setLangOpen(false); }} />
            <Link
              to="/resume"
              className="site-header__resume"
              data-tooltip={t('header.resumeLink')}
              onClick={() => setMenuOpen(false)}
            >
              <ResumeIcon className="site-header__icon" />
              <span className="site-header__resume-label">{t('header.resumeLink')}</span>
            </Link>
            <Link
              to="/documents"
              className="site-header__resume site-header__documents"
              aria-label={t('documents.title')}
              title={t('documents.title')}
              onClick={() => setMenuOpen(false)}
            >
              <DocumentsIcon className="site-header__icon" aria-hidden="true" />
              <span className="site-header__resume-label">{t('documents.title')}</span>
            </Link>
          </div>

          <div className="site-header__lang" ref={langRef}>
            <button
              className="site-header__lang-toggle"
              aria-expanded={langOpen}
              onClick={() => setLangOpen((o) => !o)}
            >
              {LANGUAGES.find((l) => l.code === i18n.language)?.label ?? 'EN'}
            </button>
            {langOpen && (
              <div className="site-header__lang-menu">
                {LANGUAGES.map((l) => (
                  <button key={l.code} onClick={() => handleLangSelect(l.code)}>
                    {l.label}
                  </button>
                ))}
              </div>
            )}
          </div>

          <button
            className="site-header__theme-toggle"
            onClick={toggleTheme}
            aria-label="Toggle theme"
          >
            {theme === 'dark' ? '☾' : '☀'}
          </button>
        </div>
      </div>
    </header>
  );
}

export default Header;
