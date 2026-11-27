import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { getInitialProjects } from '../../api/initialData.js';
import { pickText } from '../../components/ProjectCard/ProjectCard.jsx';
import ProjectCube from '../../components/ProjectCube/ProjectCube.jsx';
import ProjectConsole from '../../components/ProjectConsole/ProjectConsole.jsx';
import './ProjectPage.css';

// Страница проекта — слой ПОВЕРХ главной, а не отдельный экран.
//
// Главная остаётся смонтированной под ней: GSAP-пины, прокрутка и всё
// состояние на месте. Поэтому «Назад» не восстанавливает позицию, а просто
// убирает слой: пользователь оказывается ровно там, откуда ушёл, мгновенно и
// без пролёта по всем сценам. Маршрут вложен в «/» (см. main.jsx).
//
// ВРЕМЕННАЯ заглушка по содержимому: показывает минимум, пока настоящая
// страница проекта не готова.
const BACK = { ru: 'Назад', uk: 'Назад', en: 'Back', es: 'Volver', de: 'Zurück' };

// Куб всегда шестигранный. Пока в Django нет галереи, на все грани ложится
// обложка; когда поле gallery появится (массив ссылок или объектов с url),
// сюда придут настоящие скриншоты. Если картинок меньше шести, недостающие
// повторяются по кругу.
const CUBE_FACES = 6;

function buildGallery(project, title) {
  const raw = Array.isArray(project.gallery) ? project.gallery : [];
  const urls = raw
    .map((g) => (typeof g === 'string' ? g : g?.url || g?.image))
    .filter(Boolean);
  const list = urls.length ? urls : [project.media_url].filter(Boolean);
  if (list.length === 0) return [];
  return Array.from({ length: CUBE_FACES }, (_, i) => ({
    src: list[i % list.length],
    alt: `${title} — ${i + 1}/${CUBE_FACES}`,
  }));
}

export default function ProjectPage() {
  const { slug } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const { i18n } = useTranslation();
  const lang = (i18n.language || 'ru').split('-')[0];
  const backRef = useRef(null);
  const pageRef = useRef(null);
  const scrollRef = useRef(null);
  // Панель терминала: ProjectConsole выводит терминал в неё через портал
  const [dockEl, setDockEl] = useState(null);

  // location.key === 'default' — страницу открыли прямой ссылкой, шагнуть
  // «назад» некуда (вышли бы с сайта), поэтому идём на главную.
  const close = useCallback(() => {
    if (location.key !== 'default') navigate(-1);
    else navigate('/', { replace: true });
  }, [location.key, navigate]);

  // Пока слой открыт: фон не прокручивается, Esc закрывает, фокус на кнопке
  // «Назад», а при закрытии возвращается туда, где был (на карточку).
  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    const previousGutter = document.documentElement.style.scrollbarGutter;
    document.body.style.overflow = 'hidden';
    // Полоса прокрутки исчезает вместе со скроллом body — резервируем её
    // место, иначе главная под слоем на миг перестроится по ширине, а GSAP
    // может пересчитать пины по «чужой» ширине.
    document.documentElement.style.scrollbarGutter = 'stable';

    const previousFocus = document.activeElement;
    backRef.current?.focus({ preventScroll: true });

    const onKey = (e) => {
      if (e.key === 'Escape') close();
    };
    window.addEventListener('keydown', onKey);

    return () => {
      document.body.style.overflow = previousOverflow;
      document.documentElement.style.scrollbarGutter = previousGutter;
      window.removeEventListener('keydown', onKey);
      previousFocus?.focus?.({ preventScroll: true });
    };
  }, [close]);

  // Экранная клавиатура. На телефонах она не меняет размер страницы, а просто
  // ложится сверху и закрыла бы нижний терминал вместе со строкой ввода.
  // VisualViewport сообщает, какая часть экрана реально видна, и слой
  // подстраивается под неё. При масштабировании щипком не вмешиваемся.
  useEffect(() => {
    const vv = window.visualViewport;
    const el = pageRef.current;
    if (!vv || !el) return undefined;
    const apply = () => {
      if (vv.scale > 1.01) {
        el.style.height = '';
        el.style.top = '';
        el.style.bottom = '';
        return;
      }
      el.style.height = `${vv.height}px`;
      el.style.top = `${vv.offsetTop}px`;
      el.style.bottom = 'auto';
    };
    apply();
    vv.addEventListener('resize', apply);
    vv.addEventListener('scroll', apply);
    return () => {
      vv.removeEventListener('resize', apply);
      vv.removeEventListener('scroll', apply);
    };
  }, []);

  // Ширина полосы прокрутки нужна нижней панели, чтобы терминал стоял по
  // центру ровно под блоками
  useEffect(() => {
    const sc = scrollRef.current;
    const el = pageRef.current;
    if (!sc || !el || typeof ResizeObserver === 'undefined') return undefined;
    const apply = () => el.style.setProperty('--sbw', `${sc.offsetWidth - sc.clientWidth}px`);
    apply();
    const ro = new ResizeObserver(apply);
    ro.observe(sc);
    return () => ro.disconnect();
  }, []);

  const projects = getInitialProjects() ?? [];
  const project = projects.find((p) => String(p.slug ?? p.id) === slug);

  const title = project ? pickText(project.title, lang) : '';
  const gallery = project ? buildGallery(project, title) : [];

  return (
    <div ref={pageRef} className="project-page" role="dialog" aria-modal="true">
      <button
        ref={backRef}
        type="button"
        className="project-page__back"
        onClick={close}
      >
        ← {BACK[lang] || BACK.ru}
      </button>

      <div ref={scrollRef} className="project-page__scroll">
        <main className="project-page__content">
          {project ? (
            <>
              {gallery.length > 0 && <ProjectCube images={gallery} />}
              {/* key: при переходе к другому проекту терминал начинается заново */}
              <ProjectConsole
                key={slug}
                project={project}
                slug={slug}
                dockEl={dockEl}
                scrollRef={scrollRef}
              />
            </>
          ) : (
            <div role="status">
              <h1>{{ru:'Проект пока недоступен',uk:'Проєкт поки недоступний',en:'Project unavailable',es:'Proyecto no disponible',de:'Projekt nicht verfügbar'}[lang] || 'Project unavailable'}</h1>
              <button type="button" onClick={() => window.location.reload()}>{ {ru:'Повторить',uk:'Повторити',en:'Try again',es:'Reintentar',de:'Erneut versuchen'}[lang] || 'Try again' }</button>
            </div>
          )}
        </main>
      </div>

      <div ref={setDockEl} className="project-page__dock" />
    </div>
  );
}
