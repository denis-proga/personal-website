import { useEntranceReady } from '../../context/RouteMotionContext.jsx';
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import {
  FACES,
  easeInOutCubic,
  facing,
  faceTarget,
  frontMost,
  fromAxisAngle,
  mul,
  orthonormalize,
  rotX,
  rotY,
  toAxisAngle,
  toCss,
  transpose,
} from './cubeMath.js';
import './ProjectCube.css';

// Подписи лежат здесь, а не в файлах переводов (как и у ProjectCard): файл
// локалей остаётся нетронутым.
const UI = {
  ru: {
    label: 'Галерея проекта: 3D-куб',
    hint: 'Потяните, чтобы повернуть · нажмите на грань, чтобы увеличить',
    close: 'Закрыть',
    image: (i, n) => `Изображение ${i} из ${n}`,
  },
  uk: {
    label: 'Галерея проєкту: 3D-куб',
    hint: 'Потягніть, щоб повернути · натисніть на грань, щоб збільшити',
    close: 'Закрити',
    image: (i, n) => `Зображення ${i} з ${n}`,
  },
  en: {
    label: 'Project gallery: 3D cube',
    hint: 'Drag to rotate · tap a face to enlarge',
    close: 'Close',
    image: (i, n) => `Image ${i} of ${n}`,
  },
  es: {
    label: 'Galería del proyecto: cubo 3D',
    hint: 'Arrastra para girar · pulsa una cara para ampliar',
    close: 'Cerrar',
    image: (i, n) => `Imagen ${i} de ${n}`,
  },
  de: {
    label: 'Projektgalerie: 3D-Würfel',
    hint: 'Ziehen zum Drehen · Fläche antippen zum Vergrößern',
    close: 'Schließen',
    image: (i, n) => `Bild ${i} von ${n}`,
  },
};

const ROT_PER_PX = 0.0085; // рад на пиксель перетаскивания
const AUTO_SPIN = 0.00028; // рад/мс: ~16°/с, медленное «дыхание» в покое
const AUTO_EASE_MS = 200; // за сколько мс автовращение плавно набирает ход / гасится (без паузы и рывка)
const FRICTION_MS = 380; // постоянная затухания инерции
const MAX_SPIN = 0.006; // потолок скорости инерции, рад/мс
const ALIGN_MS = 480; // разворот нужной гранью к зрителю
const OPEN_MS = 460;
const CLOSE_MS = 380;
const FACE_RADIUS = 6; // px, должен совпадать с border-radius грани в CSS
const VIEW_RADIUS = 10;
const EASE_OUT = 'cubic-bezier(0.2, 0.7, 0.2, 1)';
const EASE_IN_OUT = 'cubic-bezier(0.65, 0, 0.35, 1)';

const rectStyle = (r, radius) => ({
  left: `${r.left}px`,
  top: `${r.top}px`,
  width: `${r.width}px`,
  height: `${r.height}px`,
  borderRadius: `${radius}px`,
});

// Куда встанет картинка на весь экран: по пропорциям оригинала, с полями
function fitRect({ w, h }) {
  const vw = document.documentElement.clientWidth;
  const vh = window.innerHeight;
  const maxW = vw * 0.92;
  const maxH = vh * 0.92;
  const aspect = w > 0 && h > 0 ? w / h : 1;
  let width = maxW;
  let height = width / aspect;
  if (height > maxH) {
    height = maxH;
    width = height * aspect;
  }
  return { left: (vw - width) / 2, top: (vh - height) / 2, width, height };
}

// Картинка «вылетает» из грани куба на весь экран и туда же возвращается.
// Грань перед этим уже повёрнута к зрителю, поэтому её экранный прямоугольник
// — честный квадрат, и переход выглядит как увеличение, а не как перекос.
function CubeViewer({ src, alt, from, natural, getReturnRect, onClosed, closeLabel, reduced }) {
  const frameRef = useRef(null);
  const backdropRef = useRef(null);
  const closingRef = useRef(false);

  useLayoutEffect(() => {
    const frame = frameRef.current;
    const backdrop = backdropRef.current;
    const target = fitRect(natural);
    Object.assign(frame.style, rectStyle(target, VIEW_RADIUS));
    if (reduced) return undefined;

    // fill: 'backwards' — до старта и во время задержки кадр стоит на грани;
    // по окончании остаётся инлайновый стиль цели, отмены анимации не нужно.
    const a1 = frame.animate([rectStyle(from, FACE_RADIUS), rectStyle(target, VIEW_RADIUS)], {
      duration: OPEN_MS,
      easing: EASE_OUT,
      fill: 'backwards',
    });
    const a2 = backdrop.animate([{ opacity: 0 }, { opacity: 1 }], {
      duration: 360,
      fill: 'backwards',
    });
    return () => {
      a1.cancel();
      a2.cancel();
    };
  }, [from, natural, reduced]);

  // При повороте экрана или изменении окна картинка остаётся по центру
  useEffect(() => {
    const onResize = () => {
      if (closingRef.current || !frameRef.current) return;
      Object.assign(frameRef.current.style, rectStyle(fitRect(natural), VIEW_RADIUS));
    };
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [natural]);

  const close = useCallback(() => {
    if (closingRef.current) return;
    closingRef.current = true;
    const frame = frameRef.current;
    const backdrop = backdropRef.current;
    if (reduced || !frame) {
      onClosed();
      return;
    }
    const current = frame.getBoundingClientRect();
    const back = getReturnRect();
    const a1 = frame.animate([rectStyle(current, VIEW_RADIUS), rectStyle(back, FACE_RADIUS)], {
      duration: CLOSE_MS,
      easing: EASE_IN_OUT,
      fill: 'forwards',
    });
    backdrop.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 320, fill: 'forwards' });
    a1.finished.then(onClosed).catch(() => {});
  }, [getReturnRect, onClosed, reduced]);

  // Esc закрывает только картинку, а не всю страницу проекта под ней.
  // Слушатель в фазе захвата и stopPropagation: страница проекта ловит Esc
  // на всплытии и до своего обработчика уже не дойдёт.
  useEffect(() => {
    const onKey = (e) => {
      if (e.key !== 'Escape') return;
      e.stopPropagation();
      close();
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [close]);

  return (
    <div className="cube-viewer" role="dialog" aria-modal="true" aria-label={alt}>
      <div ref={backdropRef} className="cube-viewer__backdrop" onClick={close} />
      <div ref={frameRef} className="cube-viewer__frame" onClick={close}>
        <img src={src} alt={alt} crossOrigin="anonymous" draggable="false" />
      </div>
      <button type="button" className="cube-viewer__close" aria-label={closeLabel} onClick={close}>
        ×
      </button>
    </div>
  );
}

const FACE_COUNT = FACES.length;

function ProjectCube({ images }) {
  const entranceReady = useEntranceReady();
  const { i18n } = useTranslation();
  const lang = (i18n.language || 'ru').split('-')[0];
  const ui = UI[lang] || UI.ru;

  const sceneRef = useRef(null);
  const cubeRef = useRef(null);
  const faceRefs = useRef([]);
  const mountedRef = useRef(true);

  // Всё, что меняется каждый кадр (ориентация, скорости, касание), живёт в
  // ref, а не в state: React не должен перерисовываться 60 раз в секунду.
  const sim = useRef(null);
  if (sim.current === null) {
    sim.current = {
      M: mul(rotX(-0.42), rotY(-0.62)), // стартовая поза: видны три грани
      vyaw: 0,
      vpitch: 0,
      dragging: false,
      busy: false,
      hover: false,
      auto: 0, // 0..1: насколько «включено» автовращение (плавно меняется)
      reduced: false,
      pointer: null,
      anim: null,
    };
  }

  const [viewer, setViewer] = useState(null);
  const [lifted, setLifted] = useState(-1);

  const paint = useCallback(() => {
    if (cubeRef.current) cubeRef.current.style.transform = toCss(sim.current.M);
  }, []);

  // Поворот в ЭКРАННЫХ осях: yaw вокруг вертикали, pitch вокруг горизонтали
  const spin = useCallback((yaw, pitch) => {
    const s = sim.current;
    s.M = orthonormalize(mul(mul(rotY(yaw), rotX(pitch)), s.M));
  }, []);

  // Главный цикл: инерция после броска и медленное вращение в покое
  useEffect(() => {
    mountedRef.current = true;
    const s = sim.current;
    s.reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    paint();
    if (!entranceReady) return;

    let raf = 0;
    let last = performance.now();
    function tick(now) {
      const dt = Math.min(50, now - last);
      last = now;
      let yaw = 0;
      let pitch = 0;

      // Автовращение включается сразу, как только куб отпустили и мышь ушла с
      // него (без паузы), и выключается, пока на него наведена мышь или его
      // держат. Переход плавный (auto меняется от 0 к 1 за доли секунды),
      // поэтому куб не рвётся с места и не замирает рывком.
      const wantAuto = !s.busy && !s.dragging && !s.hover && !s.reduced;
      s.auto += ((wantAuto ? 1 : 0) - s.auto) * (1 - Math.exp(-dt / AUTO_EASE_MS));

      if (!s.busy && !s.dragging) {
        // Инерция после броска; автовращение подмешивается к ней, не ждёт её конца
        if (Math.abs(s.vyaw) + Math.abs(s.vpitch) > 0.00002) {
          yaw += s.vyaw * dt;
          pitch += s.vpitch * dt;
          const k = Math.exp(-dt / FRICTION_MS);
          s.vyaw *= k;
          s.vpitch *= k;
        }
        if (s.auto > 0.002) yaw += AUTO_SPIN * dt * s.auto;
      }
      if (yaw !== 0 || pitch !== 0) {
        spin(yaw, pitch);
        paint();
      }
      raf = requestAnimationFrame(tick);
    }

    paint();
    raf = requestAnimationFrame(tick);
    return () => {
      mountedRef.current = false;
      cancelAnimationFrame(raf);
      cancelAnimationFrame(s.anim);
    };
  }, [paint, spin, entranceReady]);

  // Плавный поворот к заданной ориентации по кратчайшей дуге
  const animateTo = useCallback(
    (target, duration) =>
      new Promise((resolve) => {
        const s = sim.current;
        const start = s.M;
        const { axis, angle } = toAxisAngle(mul(target, transpose(start)));
        s.vyaw = 0;
        s.vpitch = 0;
        if (s.reduced || duration <= 0 || angle < 1e-4) {
          s.M = target;
          paint();
          resolve();
          return;
        }
        const t0 = performance.now();
        const step = (now) => {
          if (!mountedRef.current) {
            resolve();
            return;
          }
          const p = Math.min(1, (now - t0) / duration);
          s.M = p >= 1 ? target : mul(fromAxisAngle(axis, angle * easeInOutCubic(p)), start);
          paint();
          if (p < 1) s.anim = requestAnimationFrame(step);
          else resolve();
        };
        s.anim = requestAnimationFrame(step);
      }),
    [paint],
  );

  const openFace = useCallback(
    async (index) => {
      const s = sim.current;
      if (s.busy) return;
      s.busy = true;
      await animateTo(faceTarget(index), ALIGN_MS);
      if (!mountedRef.current) return;

      const faceEl = faceRefs.current[index];
      const img = faceEl?.querySelector('img');
      if (!faceEl) {
        s.busy = false;
        return;
      }
      const r = faceEl.getBoundingClientRect();
      setLifted(index);
      setViewer({
        index,
        from: { left: r.left, top: r.top, width: r.width, height: r.height },
        natural: { w: img?.naturalWidth || 0, h: img?.naturalHeight || 0 },
      });
    },
    [animateTo],
  );

  const getReturnRect = useCallback(() => {
    const el = faceRefs.current[viewer?.index ?? 0];
    return el ? el.getBoundingClientRect() : { left: 0, top: 0, width: 0, height: 0 };
  }, [viewer]);

  const handleClosed = useCallback(() => {
    const s = sim.current;
    setViewer(null);
    setLifted(-1);
    s.busy = false;
  }, []);

  // ---- Указатель: один жест — либо «потянул», либо «нажал» ----
  const onPointerDown = (e) => {
    const s = sim.current;
    if (s.busy) return;
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    const faceEl = e.target.closest?.('[data-face]');
    const now = performance.now();
    s.pointer = {
      id: e.pointerId,
      type: e.pointerType,
      startX: e.clientX,
      startY: e.clientY,
      lastX: e.clientX,
      lastY: e.clientY,
      lastT: now,
      face: faceEl ? Number(faceEl.dataset.face) : -1,
    };
    s.vyaw = 0;
    s.vpitch = 0;
  };

  const onPointerMove = (e) => {
    const s = sim.current;
    const p = s.pointer;
    if (!p || p.id !== e.pointerId) return;

    if (!s.dragging) {
      // Дрожь пальца или руки — не перетаскивание: пока сдвиг меньше порога,
      // жест остаётся «нажатием» на грань
      const threshold = p.type === 'mouse' ? 6 : 10;
      if (Math.hypot(e.clientX - p.startX, e.clientY - p.startY) < threshold) return;
      s.dragging = true;
      sceneRef.current.setPointerCapture(e.pointerId);
      sceneRef.current.classList.add('is-dragging');
    }

    const now = performance.now();
    const dt = Math.max(1, now - p.lastT);
    const yaw = (e.clientX - p.lastX) * ROT_PER_PX;
    const pitch = -(e.clientY - p.lastY) * ROT_PER_PX;
    spin(yaw, pitch);
    paint();

    // Скорость для инерции: сглаживаем, чтобы случайный рывок не бросил куб
    s.vyaw = s.vyaw * 0.5 + (yaw / dt) * 0.5;
    s.vpitch = s.vpitch * 0.5 + (pitch / dt) * 0.5;
    p.lastX = e.clientX;
    p.lastY = e.clientY;
    p.lastT = now;
  };

  const finishPointer = (e, cancelled) => {
    const s = sim.current;
    const p = s.pointer;
    if (!p || p.id !== e.pointerId) return;
    s.pointer = null;
    const now = performance.now();

    if (s.dragging) {
      s.dragging = false;
      sceneRef.current.classList.remove('is-dragging');
      // Задержал палец перед отпусканием — значит, остановил куб, не бросал
      if (now - p.lastT > 90 || s.reduced) {
        s.vyaw = 0;
        s.vpitch = 0;
      }
      s.vyaw = Math.max(-MAX_SPIN, Math.min(MAX_SPIN, s.vyaw));
      s.vpitch = Math.max(-MAX_SPIN, Math.min(MAX_SPIN, s.vpitch));
      return;
    }

    // Не тянули — это нажатие. Открываем только грань, которая реально
    // смотрит на зрителя (защита от попадания в невидимую заднюю стенку).
    if (!cancelled && p.face >= 0 && facing(s.M, p.face)) openFace(p.face);
  };

  const onPointerEnter = (e) => {
    if (e.pointerType === 'mouse') sim.current.hover = true;
  };
  const onPointerLeave = () => {
    sim.current.hover = false;
  };

  // ---- Клавиатура: стрелки — четверть оборота, Enter — открыть ближнюю грань ----
  const onKeyDown = async (e) => {
    const s = sim.current;
    if (s.busy) return;
    const quarter = Math.PI / 2;
    const turns = {
      ArrowRight: [quarter, 0],
      ArrowLeft: [-quarter, 0],
      ArrowUp: [0, quarter],
      ArrowDown: [0, -quarter],
    };
    if (turns[e.key]) {
      e.preventDefault();
      const [yaw, pitch] = turns[e.key];
      s.busy = true;
      await animateTo(orthonormalize(mul(mul(rotY(yaw), rotX(pitch)), s.M)), 380);
      s.busy = false;
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      openFace(frontMost(s.M));
    }
  };

  const faces = images.slice(0, FACE_COUNT);
  if (faces.length < FACE_COUNT) return null;

  return (
    <section className="project-cube" aria-label={ui.label}>
      <div
        ref={sceneRef}
        className="project-cube__scene"
        tabIndex={0}
        role="group"
        aria-label={ui.label}
        aria-describedby="project-cube-hint"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={(e) => finishPointer(e, false)}
        onPointerCancel={(e) => finishPointer(e, true)}
        onPointerEnter={onPointerEnter}
        onPointerLeave={onPointerLeave}
        onKeyDown={onKeyDown}
      >
        <div ref={cubeRef} className="project-cube__cube">
          {faces.map((img, i) => (
            <button
              key={i}
              ref={(el) => {
                faceRefs.current[i] = el;
              }}
              type="button"
              tabIndex={-1}
              data-face={i}
              className={`project-cube__face${lifted === i ? ' is-lifted' : ''}`}
              style={{ transform: FACES[i].css }}
              aria-label={ui.image(i + 1, FACE_COUNT)}
              // Нажатие мышью и пальцем обрабатывает указатель выше; click с
              // detail === 0 приходит только от клавиатуры и ассистивных
              // технологий (экранный диктор «нажимает» кнопку без указателя)
              onClick={(e) => {
                if (e.detail === 0) openFace(i);
              }}
            >
              <img
                src={img.src}
                alt={img.alt}
                width="400"
                height="400"
                draggable="false"
                crossOrigin="anonymous"
                decoding="async"
              />
            </button>
          ))}
        </div>
        <div className="project-cube__shadow" aria-hidden="true" />
      </div>

      <p id="project-cube-hint" className="project-cube__hint">
        {ui.hint}
      </p>

      {viewer &&
        createPortal(
          <CubeViewer
            src={faces[viewer.index].src}
            alt={faces[viewer.index].alt}
            from={viewer.from}
            natural={viewer.natural}
            getReturnRect={getReturnRect}
            onClosed={handleClosed}
            closeLabel={ui.close}
            reduced={sim.current.reduced}
          />,
          document.body,
        )}
    </section>
  );
}

export default ProjectCube;
