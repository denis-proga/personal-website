import { stackIconKey } from '../../utils/stackIcon.js';
import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import './ProjectCard.css';

// Только для фолбэк-данных ниже — реальные проекты с бэка несут иконку
// напрямую (adaptStack в api/endpoints.js), угадывать её по id не нужно.
const ICONS = '/icons';
const FALLBACK_ICON = {
  python: `${ICONS}/python.svg`,
  django: `${ICONS}/django.svg`,
  javascript: `${ICONS}/javascript.svg`,
  react: `${ICONS}/react.svg`,
  php: `${ICONS}/php.svg`,
  java: `${ICONS}/java.svg`,
  mysql: `${ICONS}/mysql.svg`,
  sql: `${ICONS}/sql.svg`,
  html5: `${ICONS}/html5.svg`,
  css3: `${ICONS}/css3.svg`,
  github: `${ICONS}/github.svg`,
};

function fallbackStack(ids) {
  return ids.map((id) => ({ id, name: id, icon: FALLBACK_ICON[id] }));
}

// Подписи карточки лежат здесь, а не в файлах переводов: файл локалей у нас
// под особой охраной, и ради пяти коротких строк его трогать не стоит.
// Когда страница проекта будет готова, перенесём всё в i18n одним заходом.
const UI = {
  ru: {
    details: 'Подробнее',
    github: 'Код на GitHub',
    live: 'Открыть работающий проект',
    more: 'Ещё технологии',
    close: 'Закрыть',
    zoom: 'увеличить',
    h: 'ч',
    d: 'д',
  },
  uk: {
    details: 'Детальніше',
    github: 'Код на GitHub',
    live: 'Відкрити працюючий проєкт',
    more: 'Ще технології',
    close: 'Закрити',
    zoom: 'збільшити',
    h: 'год',
    d: 'д',
  },
  en: {
    details: 'Details',
    github: 'Source code on GitHub',
    live: 'Open live project',
    more: 'More technologies',
    close: 'Close',
    zoom: 'enlarge',
    h: 'h',
    d: 'd',
  },
  es: {
    details: 'Ver detalles',
    github: 'Código en GitHub',
    live: 'Abrir proyecto en vivo',
    more: 'Más tecnologías',
    close: 'Cerrar',
    zoom: 'ampliar',
    h: 'h',
    d: 'd',
  },
  de: {
    details: 'Details',
    github: 'Quellcode auf GitHub',
    live: 'Live-Projekt öffnen',
    more: 'Weitere Technologien',
    close: 'Schließen',
    zoom: 'vergrößern',
    h: 'Std',
    d: 'T',
  },
};

const MAX_VISIBLE_STACK = 6;

// 44 -> "44 h · 1 d 20 h" (единицы зависят от языка сайта)
function formatDuration(totalHours, ui) {
  const days = Math.floor(totalHours / 24);
  const hours = totalHours % 24;
  if (days === 0) return `${totalHours} ${ui.h}`;
  const rest = hours > 0 ? ` ${hours} ${ui.h}` : '';
  return `${totalHours} ${ui.h} · ${days} ${ui.d}${rest}`;
}

// title/short_description с реального бэка — объект {ru, uk, en, es, de},
// у фолбэк-проектов (ProjectsGrid.jsx) — просто строка на русском.
function pickText(value, lang) {
  if (typeof value === 'string') return value;
  if (!value) return '';
  return value[lang] || value.ru || '';
}

function GithubIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path
        fill="currentColor"
        d="M12 .5C5.65.5.5 5.65.5 12c0 5.08 3.29 9.39 7.86 10.91.58.1.79-.25.79-.56v-2c-3.2.7-3.87-1.37-3.87-1.37-.52-1.33-1.28-1.69-1.28-1.69-1.04-.71.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.77 2.7 1.26 3.36.96.1-.75.4-1.26.73-1.55-2.55-.29-5.24-1.28-5.24-5.69 0-1.26.45-2.28 1.19-3.09-.12-.29-.52-1.46.11-3.05 0 0 .97-.31 3.17 1.18a11 11 0 0 1 5.78 0c2.2-1.49 3.17-1.18 3.17-1.18.63 1.59.23 2.76.11 3.05.74.81 1.19 1.83 1.19 3.09 0 4.42-2.69 5.39-5.25 5.68.41.36.78 1.06.78 2.14v3.17c0 .31.21.67.8.56A11.51 11.51 0 0 0 23.5 12C23.5 5.65 18.35.5 12 .5Z"
      />
    </svg>
  );
}

function ExternalIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none">
      <path
        d="M14 4h6v6M20 4l-9 9M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function ProjectCard({ project }) {
  const { t, i18n } = useTranslation();
  const lang = (i18n.language || 'ru').split('-')[0];
  const ui = UI[lang] || UI.ru;

  const [zoomed, setZoomed] = useState(false);
  const coverRef = useRef(null);
  const closeRef = useRef(null);

  const {
    id,
    slug,
    media_url,
    title,
    short_description,
    description,
    total_hours,
    status,
    github_url,
    live_url,
    made_with,
    client_name,
    cover_position,
    stack = [],
  } = project;

  const displayTitle = pickText(title, lang);
  // Короткое описание на нужном языке показываем целиком. Пока его не
  // заполнили, берём начало полного описания и обрезаем, чтобы карточка не
  // раздувалась: для этого случая в CSS есть класс --clamped.
  const ownShort = typeof short_description === 'string' ? short_description : short_description?.[lang];
  const displayDescription =
    ownShort || pickText(description, lang) || pickText(short_description, lang);
  const teaserClamped = !ownShort && typeof short_description !== 'string';
  const detailsHref = `/projects/${slug ?? id}`;

  // Лайтбокс: Esc закрывает, фон страницы не прокручивается, фокус уходит на
  // крестик и возвращается на обложку. Окно рисуется в body через портал,
  // поэтому высота страницы не меняется и пины GSAP не страдают.
  useEffect(() => {
    if (!zoomed) return undefined;

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    closeRef.current?.focus();

    const onKey = (e) => {
      if (e.key === 'Escape') setZoomed(false);
    };
    window.addEventListener('keydown', onKey);

    const cover = coverRef.current;
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener('keydown', onKey);
      cover?.focus({ preventScroll: true });
    };
  }, [zoomed]);

  const lightbox = (
    // Клик по фону закрывает; клавиатуре и экранным дикторам хватает
    // крестика и Esc, поэтому у самого фона отдельной роли кнопки нет.
    <div
      className="project-card__lightbox"
      role="dialog"
      aria-modal="true"
      aria-label={displayTitle}
      onClick={() => setZoomed(false)}
    >
      <button
        ref={closeRef}
        type="button"
        className="project-card__lightbox-close"
        aria-label={ui.close}
        onClick={() => setZoomed(false)}
      >
        ×
      </button>
      <img
        className="project-card__lightbox-img"
        src={media_url}
        alt={displayTitle}
        crossOrigin="anonymous"
      />
    </div>
  );

  const hasDuration = Boolean(total_hours || status);
  const visibleStack = stack.slice(0, MAX_VISIBLE_STACK);
  const hiddenStack = stack.slice(MAX_VISIBLE_STACK);

  return (
    <article className="project-card">
      {/* Обложка — кнопка «увеличить». Она поднята над растянутой ссылкой
          на страницу проекта (z-index в CSS), поэтому клик по картинке
          открывает лайтбокс, а клик по остальной карточке ведёт в проект. */}
      <button
        ref={coverRef}
        type="button"
        className="project-card__cover"
        onClick={() => setZoomed(true)}
        aria-label={`${displayTitle} — ${ui.zoom}`}
        style={cover_position ? { '--cover-position': cover_position } : undefined}
      >
        {/* width/height обязательны при loading="lazy": браузер заранее знает
            пропорции, карточка не дёргается, а высота страницы не меняется
            под уже построенными пинами GSAP. Реальный размер задаёт CSS.
            crossOrigin убирает сторонние куки Cloudinary. */}
        <img
          src={media_url}
          alt=""
          width="640"
          height="400"
          loading="lazy"
          crossOrigin="anonymous"
        />
      </button>

      <div className="project-card__body">
        <h3 className="project-card__title">{displayTitle}</h3>
        <p className={`project-card__teaser${teaserClamped ? ' project-card__teaser--clamped' : ''}`}>
          {displayDescription}
        </p>

        {(hasDuration || made_with || client_name) && (
          <ul className="project-card__badges">
            {hasDuration && (
              <li className="project-card__badge project-card__badge--time">
                {status === 'in-progress'
                  ? t('projects.inProgress')
                  : formatDuration(total_hours, ui)}
              </li>
            )}
            {made_with && (
              <li className="project-card__badge">{t(`projects.madeWith.${made_with}`)}</li>
            )}
            {client_name && <li className="project-card__badge">{client_name}</li>}
          </ul>
        )}

        {stack.length > 0 && (
          <ul className="project-card__stack">
            {visibleStack.map((s) => (
              <li key={s.id} className="project-card__stack-badge" title={s.name}>
                {/* Иконки крошечные, поэтому без lazy; размеры заданы явно,
                    чтобы кружки не схлопывались до нуля */}
                <img src={s.icon} alt={s.name} data-icon={stackIconKey(s.name)} width="20" height="20" crossOrigin="anonymous" />
              </li>
            ))}
            {hiddenStack.length > 0 && (
              <li
                className="project-card__stack-badge project-card__stack-badge--more"
                title={`${ui.more}: ${hiddenStack.map((s) => s.name).join(', ')}`}
              >
                +{hiddenStack.length}
              </li>
            )}
          </ul>
        )}

        <div className="project-card__actions">
          {/* Единственная ссылка на страницу проекта. Её ::after растянут на
              всю карточку (см. CSS), поэтому клик по любому месту карточки
              ведёт сюда, а внутри карточки нет вложенных ссылок. Иконки
              справа подняты над этим слоем. */}
          <Link
            to={detailsHref}
            className="project-card__details"
            aria-label={`${ui.details}: ${displayTitle}`}
          >
            <span>{ui.details}</span>
            <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none">
              <path
                d="M5 12h14M13 6l6 6-6 6"
                stroke="currentColor"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </Link>

          {github_url && (
            <a
              href={github_url}
              target="_blank"
              rel="noreferrer noopener"
              className="project-card__icon-btn"
              aria-label={`${ui.github}: ${displayTitle}`}
              title="GitHub"
            >
              <GithubIcon />
            </a>
          )}
          {live_url && (
            <a
              href={live_url}
              target="_blank"
              rel="noreferrer noopener"
              className="project-card__icon-btn"
              aria-label={`${ui.live}: ${displayTitle}`}
              title="Live"
            >
              <ExternalIcon />
            </a>
          )}
        </div>
      </div>
      {zoomed && createPortal(lightbox, document.body)}
    </article>
  );
}

export default ProjectCard;
export { fallbackStack, pickText, formatDuration, UI as CARD_UI };
