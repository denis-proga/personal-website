import { lazy, Suspense, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Outlet } from 'react-router-dom';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { ThemeProvider } from './context/ThemeContext.jsx';
import IntroAnimation from './components/IntroAnimation/IntroAnimation.jsx';
import Header from './components/Header/Header.jsx';
import ScrollNav from './components/ScrollNav/ScrollNav.jsx';
import AboutText from './components/AboutText/AboutText.jsx';
import ScrollHint from './components/ScrollHint/ScrollHint.jsx';
import SiteGuide from './components/SiteGuide/SiteGuide.jsx';
import StackSection from './components/StackSection/StackSection.jsx';
import ProjectsGrid from './components/ProjectsGrid/ProjectsGrid.jsx';
import CurtainReveal from './components/CurtainReveal/CurtainReveal.jsx';
import { readSavedScroll, clearSavedScroll } from './utils/returnPosition.js';

// Череп тянет за собой Three.js — самую тяжёлую библиотеку проекта.
// При обычном import она попадала в главный бандл, и браузер обязан был
// распарсить её ДО первой отрисовки, хотя в первую секунду череп никому не
// нужен. Через lazy() Three.js уезжает в отдельный файл и подгружается
// после того, как страница уже показана.
const SkullAnimation = lazy(() => import('./components/SkullAnimation/SkullAnimation.jsx'));

gsap.registerPlugin(ScrollTrigger);

// Мобильные браузеры меняют высоту окна, когда прячут и показывают адресную
// строку при скролле. По умолчанию ScrollTrigger считает это изменением
// размера экрана и пересчитывает все точки — прямо посреди активного пина.
// Из-за этого на телефоне секции дёргались и подпрыгивали на ровном месте.
// С этим флагом смена высоты от адресной строки игнорируется, а настоящий
// поворот экрана по-прежнему обрабатывается.
ScrollTrigger.config({ ignoreMobileResize: true });

// Порядок секций = порядок скролла по ТЗ:
// 1. Intro (заезд в монитор) -> 2. Header (сразу виден) ->
// 3. Обо мне (печатающийся текст) + череп справа ->
// 4. Stack -> 5. Projects (карточки, тянутся из /api/projects/)
// Пропуск интро при возврате с резюме.
//
// Резюме открывается в новой вкладке, но кнопка "Назад" на резюме — это
// клиентский переход react-router (<Link to="/">) внутри ТОЙ ЖЕ вкладки:
// страница не перезагружается, React просто меняет ResumePage на App.
// Поэтому sessionStorage тут работает штатно — он живёт всю жизнь вкладки,
// а не привязан к конкретному экрану внутри неё. ResumeNav перед переходом
// назад выставляет флаг; здесь мы его читаем и сразу стираем — одноразово,
// именно на этот единственный переход. Обычная перезагрузка (F5) флага не
// находит и всегда показывает интро заново, как и должно быть.
const RETURN_FLAG = 'portfolio_skip_intro_once';

// Чистая функция, без побочных эффектов: только читает, ничего не стирает.
// React.StrictMode в деве вызывает инициализатор useState ДВАЖДЫ — если бы
// стирание флага было здесь же, первый вызов его бы уже удалил, а второй
// (тот, чей результат React реально использует) находил бы пустоту и
// показывал интро заново, несмотря на корректно выставленный флаг.
function readSkipIntro() {
  // Ручной пропуск при отладке: /?skipIntro=1
  if (new URLSearchParams(window.location.search).has('skipIntro')) return true;

  // Прямая ссылка на проект открывается поверх сайта без интро
  if (window.location.pathname.startsWith('/projects/')) return true;

  try {
    return sessionStorage.getItem(RETURN_FLAG) === 'true';
  } catch {
    return false;
  }
}

function App() {
  const { t } = useTranslation();
  const [introDone, setIntroDone] = useState(readSkipIntro);
  const [introRevealing, setIntroRevealing] = useState(false);

  // Позиция прокрутки со страницы проекта. Восстанавливаем её только при
  // возврате без интро: если интро всё-таки играет, прыгать вниз нельзя.
  const [savedScroll] = useState(() => (readSkipIntro() ? readSavedScroll() : null));

  // Стираем флаг здесь, а не в инициализаторе состояния: removeItem на уже
  // отсутствующем ключе — просто no-op, поэтому двойной вызов эффекта в
  // StrictMode (мод "монтируем -> размонтируем -> монтируем снова") ничего
  // не ломает, в отличие от чтения с удалением в одном месте.
  useEffect(() => {
    try {
      sessionStorage.removeItem(RETURN_FLAG);
      clearSavedScroll();
    } catch {
      /* приватный режим — не критично */
    }
  }, []);

  // Возврат со страницы проекта: ставим прокрутку туда, где пользователь был.
  // Пины (StackSection, CurtainReveal) достраивают высоту страницы уже после
  // первого рендера, поэтому одной попытки мало: до этого момента браузер
  // обрезает прокрутку по короткой странице. Повторяем каждые 150 мс, пока
  // позиция не удержится несколько проверок подряд (или не истечёт ~4.5 с).
  // Как только пользователь сам шевельнулся, перестаём — не спорим с ним.
  useEffect(() => {
    if (savedScroll == null) return undefined;

    let timerId;
    let attempts = 0;
    let stableChecks = 0;
    const userEvents = ['wheel', 'touchstart', 'keydown', 'pointerdown'];

    function stop() {
      clearTimeout(timerId);
      userEvents.forEach((name) => window.removeEventListener(name, stop));
    }

    function attempt() {
      window.scrollTo(0, savedScroll);
      ScrollTrigger.update();

      const reached = Math.abs(window.scrollY - savedScroll) <= 2;
      stableChecks = reached ? stableChecks + 1 : 0;
      attempts += 1;

      if (stableChecks >= 6 || attempts >= 30) {
        stop();
        return;
      }
      timerId = setTimeout(attempt, 150);
    }

    userEvents.forEach((name) =>
        window.addEventListener(name, stop, { passive: true, once: true }),
    );
    attempt();

    return stop;
  }, [savedScroll]);

  const handleIntroReveal = useCallback(() => setIntroRevealing(true), []);
  const handleIntroFinish = useCallback(() => {
    setIntroDone(true);
    setIntroRevealing(false);
  }, []);

  // Пин-секции (StackSection, CurtainReveal) замеряют высоту страницы один
  // раз при монтировании GSAP-таймлайна. Фолбэк-данные были лёгкими SVG —
  // рендерились мгновенно, замер был верным. Реальные картинки с бэка
  // (скриншоты проектов, иконки) грузятся асинхронно и меняют высоту
  // страницы ПОСЛЕ этого замера — точки скролла у GSAP остаются старыми,
  // и рассинхрон каскадом ломает все секции ниже той, где картинка
  // догрузилась позже всех. `load` не всплывает у <img>, но перехватывается
  // на фазе капчура — поэтому слушаем на window с capture: true, это ловит
  // загрузку любой картинки на странице, а не только уже известных сейчас.
  //
  // Пересчёт отложен на 200 мс после ПОСЛЕДНЕЙ загрузившейся картинки:
  // иконки стека приходят пачкой, и refresh на каждую означал десяток
  // пересчётов подряд, каждый из которых дёргал активный пин. Теперь
  // пересчёт ровно один, когда пачка закончилась.
  useEffect(() => {
    let timerId;
    function scheduleRefresh() {
      clearTimeout(timerId);
      timerId = setTimeout(() => ScrollTrigger.refresh(), 200);
    }
    function handleLoad(event) {
      if (event.target.tagName !== 'IMG') return;
      // Картинки на слое проекта главную не меняют — пересчёт пинов не нужен
      if (event.target.closest('.project-page')) return;
      scheduleRefresh();
    }
    const observer = new ResizeObserver(scheduleRefresh);
    observer.observe(document.getElementById('about'));
    window.addEventListener('load', handleLoad, true);
    return () => {
      clearTimeout(timerId);
      observer.disconnect();
      window.removeEventListener('load', handleLoad, true);
    };
  }, []);

  // Пока идёт интро — блокируем скролл, чтобы нельзя было "убежать" вперёд
  useEffect(() => {
    document.body.style.overflow = introDone ? '' : 'hidden';
  }, [introDone]);

  return (
    <ThemeProvider>
      {!introDone && <IntroAnimation onReveal={handleIntroReveal} onFinish={handleIntroFinish} />}

      <div className={`site-content ${introDone || introRevealing ? 'site-content--visible' : ''} ${introRevealing ? 'site-content--intro-reveal' : ''}`}>
        <ScrollNav />
        <main>
          <section id="about" className="section about-section">
            <Header />
            <div className="about-section__layout">
              <div className="about-section__text">
                <AboutText active={introDone} />
                <div className="about-service-links"><a href="/it">{t('it.title')} ↗</a><a href="/lessons">{t('lessons.title')} ↗</a></div>
                <SiteGuide />
              </div>
              {/* Заглушка того же размера, что и сам череп: место под него
                  занято с первого кадра, поэтому когда компонент подгрузится,
                  страница не дёрнется и соседние блоки не поедут. */}
              <Suspense fallback={<div className="skull-animation" aria-hidden="true" />}>
                {introDone ? <SkullAnimation /> : <div className="skull-animation" aria-hidden="true" />}
              </Suspense>
            </div>
            <ScrollHint active={introDone} />
          </section>

          <StackSection />

          <CurtainReveal>
            <ProjectsGrid />
          </CurtainReveal>
        </main>
        {/* Футер решили не делать — см. обсуждение: скролл-анимационный сайт,
            футер будет мешать. Если понадобится — добавляем сюда. */}
      </div>
      <Suspense fallback={null}>
        <Outlet />
      </Suspense>
    </ThemeProvider>
  );
}

export default App;
