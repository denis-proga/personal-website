import { useEntranceReady } from '../../context/RouteMotionContext.jsx';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { COMMANDS, CONSOLE_UI, REVEAL_ALL, matchCommand } from './consoleText.js';
import { CARD_UI, formatDuration, pickText } from '../ProjectCard/ProjectCard.jsx';
import MatrixText, { matrixDuration, matrixSpread } from './MatrixText.jsx';
import StackRide, { rideDuration } from './StackRide.jsx';
import FactsBlock, { factsDuration } from './FactsBlock.jsx';
import LinksBlock, { linksDuration } from './LinksBlock.jsx';
import './ProjectConsole.css';

const MAX_LINES = 60;

// Цвет строки терминала по её тегу: [!] предупреждение, [*] процесс,
// [i] справка, [+] успех. Так тексты приветствия остаются обычными строками.
const TAG_KIND = { '[!]': 'warn', '[*]': 'info', '[i]': 'dim', '[+]': 'ok' };
const asLine = (item) =>
  typeof item === 'string' ? { kind: TAG_KIND[item.slice(0, 3)] || 'dim', text: item } : item;
const GLYPHS = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#$%&@*+<>/=';

// Какие команды вообще имеют смысл для этого проекта: нет стека в данных —
// нет и команды stack. Пустые блоки пользователю не нужны.
function hasData(key, p) {
  switch (key) {
    case 'stack':
      return Array.isArray(p.stack) && p.stack.length > 0;
    case 'facts':
      return Boolean(p.total_hours || p.status || p.made_with || p.client_name);
    case 'links':
      return Boolean(p.github_url || p.live_url);
    default:
      return true;
  }
}

// Что уже расшифровано. Хранится в памяти приложения, а не в sessionStorage:
// пока человек ходит по сайту (закрыл проект и открыл снова), открытое
// сохраняется и показывается сразу, а при перезагрузке страницы память
// очищается, и все анимации идут заново с чистого листа.
export const consoleMemory = new Map();

function readRevealed(key, available) {
  const saved = consoleMemory.get(key);
  return Array.isArray(saved) ? saved.filter((k) => available.some((c) => c.key === k)) : [];
}

// Куда ставить блок при прокрутке: чуть ниже кнопки «Назад» (на телефоне она
// занимает левый верхний угол и иначе перекрыла бы текст)
const TOP_OFFSET = 64;

// Высота свёрнутого терминала (полоски со стрелкой), px. Совпадает с --bar-h в CSS
const BAR_H = 44;

// Стандартный отступ под последним блоком, px. Совпадает с .pcon__tail в CSS
const BASE_TAIL = 56;

const easeInOutCubic = (p) => (p < 0.5 ? 4 * p * p * p : 1 - ((-2 * p + 2) ** 3) / 2);

// Своя плавная прокрутка вместо scrollIntoView({behavior:'smooth'}): нужно
// знать, когда она ДОЕХАЛА (после этого стартует анимация блока), а родная
// не сообщает об окончании и у каждого браузера длится по-разному. Если
// пользователь сам взялся за колесо или экран, уступаем ему.
function smoothScrollTo(el, rawTarget, reduced, areaHeight = el.clientHeight) {
  return new Promise((resolve) => {
    const max = Math.max(0, el.scrollHeight - areaHeight);
    const target = Math.max(0, Math.min(max, rawTarget));
    const from = el.scrollTop;
    const dist = target - from;
    if (reduced || Math.abs(dist) < 2) {
      el.scrollTop = target;
      resolve();
      return;
    }
    const duration = Math.max(450, Math.min(1100, 350 + Math.abs(dist) * 0.45));
    const t0 = performance.now();
    const userEvents = ['wheel', 'touchstart', 'pointerdown'];
    let raf = 0;
    const stop = () => {
      cancelAnimationFrame(raf);
      userEvents.forEach((n) => el.removeEventListener(n, stop));
      resolve();
    };
    userEvents.forEach((n) => el.addEventListener(n, stop, { passive: true, once: true }));
    const step = (now) => {
      const p = Math.min(1, (now - t0) / duration);
      el.scrollTop = from + dist * easeInOutCubic(p);
      if (p < 1) raf = requestAnimationFrame(step);
      else stop();
    };
    raf = requestAnimationFrame(step);
  });
}

// Пока идёт анимация длинного блока (описание может быть на несколько экранов),
// страница сама едет вслед за «фронтом» анимации: он всегда на уровне ~40% высоты
// экрана, и весь экран занят только ею. Назад не прокручиваем; как только
// пользователь сам взялся за колесо или экран, уступаем ему.
function followBlock(sc, el, durationMs, areaHeight) {
  const t0 = performance.now();
  const userEvents = ['wheel', 'touchstart', 'pointerdown'];
  let raf = 0;
  let stopped = false;
  const stop = () => {
    stopped = true;
    cancelAnimationFrame(raf);
    userEvents.forEach((n) => sc.removeEventListener(n, stop));
  };
  userEvents.forEach((n) => sc.addEventListener(n, stop, { passive: true, once: true }));
  const loop = (now) => {
    if (stopped) return;
    const p = Math.min(1, (now - t0) / durationMs);
    const r = el.getBoundingClientRect();
    const top = sc.scrollTop + r.top - sc.getBoundingClientRect().top;
    const target = Math.min(top + p * r.height - areaHeight * 0.4, sc.scrollHeight - areaHeight);
    if (target > sc.scrollTop) sc.scrollTop += Math.max(0.6, (target - sc.scrollTop) * 0.1);
    if (p < 1) raf = requestAnimationFrame(loop);
  };
  raf = requestAnimationFrame(loop);
  return stop;
}

// Сколько длится анимация блока, мс. Нужна, чтобы следующий блок начинал
// появляться только когда предыдущий закончил. Формулы совпадают с теми,
// что задают сами анимации ниже и в CSS.
function animationMs(key, p, text) {
  switch (key) {
    case 'title':
      return Math.min(1500, 400 + text.title.length * 40);
    case 'about':
      return matrixDuration(text.about.length);
    case 'stack':
      return rideDuration(p.stack.length);
    case 'facts':
      return factsDuration(p);
    default:
      return linksDuration();
  }
}

// ---------- Анимации появления блоков ----------

// «Расшифровка»: буквы мельтешат и слева направо встают на место. Итоговый
// текст лежит в потоке невидимым — он держит высоту блока, поэтому страница
// не прыгает; мельтешение рисуется поверх.
function DecryptText({ text, reduced }) {
  const fxRef = useRef(null);
  const [done, setDone] = useState(reduced);

  useEffect(() => {
    if (reduced) return undefined;
    const el = fxRef.current;
    const total = Math.min(1500, 400 + text.length * 40);
    let raf = 0;
    let start = 0;
    const t0 = performance.now();

    const frame = (now) => {
      if (now < t0) {
        raf = requestAnimationFrame(frame);
        return;
      }
      start ||= now;
      const p = Math.min(1, (now - start) / total);
      const resolved = Math.floor(p * text.length);
      let out = '';
      for (let i = 0; i < text.length; i += 1) {
        const ch = text[i];
        out += i < resolved || ch === ' ' ? ch : GLYPHS[Math.floor(Math.random() * GLYPHS.length)];
      }
      if (el) el.textContent = out;
      if (p < 1) raf = requestAnimationFrame(frame);
      else setDone(true);
    };
    if (el) el.textContent = text.replace(/\S/g, '▒');
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  }, [text, reduced]);

  return (
    <span className={`pcon-dec${done ? ' pcon-dec--done' : ''}`}>
      <span className="pcon-dec__final">{text}</span>
      {!done && <span ref={fxRef} className="pcon-dec__fx" aria-hidden="true" />}
    </span>
  );
}

// ---------- Основной компонент ----------

// Терминал, которым пользователь «расшифровывает» страницу проекта, и блоки
// содержимого под ним. Каждая команда открывает свой блок и сама прокручивает
// страницу к нему.
export default function ProjectConsole({ project, slug, dockEl, scrollRef }) {
  const entranceReady = useEntranceReady();
  const { t, i18n } = useTranslation();
  const lang = (i18n.language || 'ru').split('-')[0];
  const ui = CONSOLE_UI[lang] || CONSOLE_UI.ru;
  const cardUi = CARD_UI[lang] || CARD_UI.ru;

  const available = useMemo(() => COMMANDS.filter((c) => hasData(c.key, project)), [project]);
  const storageKey = `portfolio_console:${slug}`;

  // Что было открыто в прошлый раз, показываем сразу, без анимации
  const [initialRevealed] = useState(() => readRevealed(storageKey, available));
  const [revealed, setRevealed] = useState(initialRevealed);
  const [lines, setLines] = useState([]);
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  const [announce, setAnnounce] = useState('');
  // Терминал развёрнут или свёрнут в полоску. Пока блоки проявляются, он свёрнут:
  // внимание только на анимации
  const [open, setOpen] = useState(true);

  const panelRef = useRef(null);
  const tailRef = useRef(null);
  const aliveRef = useRef(false);
  const outRef = useRef(null);
  const inputRef = useRef(null);
  const blockRefs = useRef({});
  const timers = useRef(new Set());
  const idRef = useRef(0);
  const busyRef = useRef(false);
  const revealedRef = useRef(revealed);

  const reduced = useMemo(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches, []);
  const canHover = useMemo(() => window.matchMedia('(hover: hover)').matches, []);

  const title = pickText(project.title, lang);
  const nextDef = available.find((c) => !revealed.includes(c.key));

  const markBusy = useCallback((v) => {
    busyRef.current = v;
    setBusy(v);
  }, []);

  const later = useCallback((fn, ms) => {
    const id = setTimeout(() => {
      timers.current.delete(id);
      fn();
    }, ms);
    timers.current.add(id);
  }, []);

  // Вывод строк терминала по одной, как будто он их печатает. Возвращает
  // момент (мс), когда выйдет последняя, чтобы дальше действовать после неё.
  const emit = useCallback(
    (items, startDelay = 0, stepMs = 110) => {
      const step = reduced ? 0 : stepMs;
      items.forEach((item, i) => {
        later(() => {
          setLines((l) => [...l.slice(-MAX_LINES), { id: (idRef.current += 1), ...asLine(item) }]);
        }, startDelay + i * step);
      });
      return startDelay + Math.max(0, items.length - 1) * step;
    },
    [later, reduced],
  );

  const wait = useCallback((ms) => new Promise((resolve) => later(resolve, ms)), [later]);

  // Где окажется блок, когда его откроют: на месте следующего уже открытого
  // блока, а если такого нет — в конце списка. Блока ещё нет, поэтому
  // прокручиваем к его будущему месту, а не к нему самому.
  const slotTop = useCallback(
    (key) => {
      const sc = scrollRef.current;
      if (!sc) return 0;
      const order = available.map((c) => c.key);
      const following = order
        .slice(order.indexOf(key) + 1)
        .map((k) => blockRefs.current[k])
        .find(Boolean);
      const anchor = blockRefs.current[key] || following || tailRef.current;
      return sc.scrollTop + anchor.getBoundingClientRect().top - sc.getBoundingClientRect().top - TOP_OFFSET;
    },
    [available, scrollRef],
  );

  // Запас прокрутки под блоками. К ещё не существующему блоку можно докрутить,
  // только если под ним есть место, поэтому перед прокруткой запас раздувается
  // на высоту экрана. А после того как всё открыто, он сжимается до того, что
  // уже прокручено: пустота после последнего блока не должна быть бесконечной,
  // а текущее положение страницы при сжатии не должно сдвигаться.
  // Высота прокручиваемой области, когда терминал свёрнут. Во время сворачивания
  // область растёт на глазах, а прокрутку и запас считаем сразу по конечному
  // размеру: вместе с областью над панелью высота страницы постоянна.
  const closedAreaHeight = useCallback(() => {
    const sc = scrollRef.current;
    if (!sc) return 0;
    if (!dockEl) return sc.clientHeight;
    const cs = getComputedStyle(dockEl);
    const padV = parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom);
    return sc.clientHeight + dockEl.offsetHeight - padV - BAR_H;
  }, [dockEl, scrollRef]);

  const growTail = useCallback(() => {
    if (tailRef.current) tailRef.current.style.height = `${closedAreaHeight()}px`;
  }, [closedAreaHeight]);

  // Оптимальный отступ под последним блоком — один и тот же всегда: и когда
  // страницу открыли заново, и когда блоки только что открыли здесь. Запас
  // прокрутки нужен лишь на время анимации (докрутить к будущему месту блока),
  // потом он убирается: inline-высота снимается, и остаётся CSS-значение.
  const resetTail = useCallback(() => {
    if (tailRef.current) tailRef.current.style.height = '';
  }, []);

  // После разблокировки: если страница прокручена дальше, чем позволяет обычный
  // отступ под последним блоком, плавно подъезжаем к «нижнему» положению (отчёт
  // целиком виден, под последним блоком стандартный отступ). Резать запас
  // раньше нельзя: браузер дёрнул бы страницу.
  const settle = useCallback(async (key) => {
    const sc = scrollRef.current;
    const tail = tailRef.current;
    if (!sc || !tail) return;
    const term = panelRef.current?.firstElementChild;
    const openArea = closedAreaHeight() - ((term ? term.offsetHeight : 0) - BAR_H);
    const tailTop = sc.scrollTop + tail.getBoundingClientRect().top - sc.getBoundingClientRect().top;
    // Обычно «нижнее» положение: отчёт целиком на экране, под ним отступ. Но
    // если последний открытый блок выше экрана (длинное описание), прижимать
    // к низу нельзя: человек увидел бы конец текста вместо начала. Тогда
    // страница встаёт так, чтобы начало блока было вверху экрана.
    let finalTop = Math.max(0, tailTop + BASE_TAIL - openArea);
    const block = key ? blockRefs.current[key] : null;
    if (block && block.offsetHeight > openArea - TOP_OFFSET - BASE_TAIL) {
      const blockTop = sc.scrollTop + block.getBoundingClientRect().top - sc.getBoundingClientRect().top;
      finalTop = Math.max(0, blockTop - TOP_OFFSET);
    }
    if (sc.scrollTop > finalTop + 1) await smoothScrollTo(sc, finalTop, reduced, openArea);
  }, [closedAreaHeight, reduced, scrollRef]);

  const scrollToBlock = useCallback(
    (key) => {
      if (!scrollRef.current) return Promise.resolve();
      growTail();
      return smoothScrollTo(scrollRef.current, slotTop(key), reduced, closedAreaHeight());
    },
    [closedAreaHeight, growTail, reduced, scrollRef, slotTop],
  );

  // Открывает блоки ПО ОДНОМУ. Для каждого: плавная прокрутка к его месту,
  // и только когда она доехала — блок появляется и играет свою анимацию;
  // следующий начинается после того, как предыдущий закончил.
  const playUnlock = useCallback(
    async (keys) => {
      const text = { title, about: pickText(project.description ?? project.short_description, lang) };
      let lastKey;
      for (const key of keys) {
        if (!aliveRef.current) return undefined;
        await scrollToBlock(key);
        if (!aliveRef.current) return undefined;
        revealedRef.current = [...revealedRef.current, key];
        setRevealed(revealedRef.current);
        setAnnounce(ui.announce(COMMANDS.find((c) => c.key === key).file));

        // Длинное описание: страница едет за анимацией
        let stopFollow = null;
        if (key === 'about' && !reduced) {
          await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
          const block = blockRefs.current.about;
          // Следим только за «дождливым» началом: остаток длинного описания
          // просто проявляется, и ехать за ним до конца не нужно
          const el = block && (block.querySelector('.mx__head') || block);
          if (el && scrollRef.current) {
            stopFollow = followBlock(scrollRef.current, el, matrixSpread(text.about.length), closedAreaHeight());
          }
        }
        await wait(reduced ? 0 : animationMs(key, project, text) + 250);
        if (stopFollow) stopFollow();
        lastKey = key;
      }
      return lastKey;
    },
    [closedAreaHeight, lang, project, reduced, scrollRef, scrollToBlock, title, ui, wait],
  );

  const finish = useCallback(() => {
    markBusy(false);
    // На устройствах с мышью возвращаем фокус в строку ввода: можно сразу
    // писать следующую команду. На телефоне не трогаем — иначе клавиатура
    // выскакивала бы после каждого нажатия на подсказку.
    if (canHover) inputRef.current?.focus({ preventScroll: true });
  }, [canHover, markBusy]);

  // Конец разблокировки: терминал сам разворачивается, как будто нажали на
  // стрелку. Внимание пользователя всё это время было на анимации.
  const finishUnlock = useCallback(async (lastKey) => {
    await wait(reduced ? 0 : 150);
    setOpen(true);
    // Одновременно с возвратом терминала страница плавно занимает итоговое положение
    await settle(lastKey);
    // Панель терминала едет ~0,42 с; запас режем только когда она доехала,
    // иначе рост её высоты сдвинул бы страницу
    await wait(reduced ? 0 : 480);
    resetTail();
    markBusy(false);
    if (canHover) later(() => inputRef.current?.focus({ preventScroll: true }), 100);
  }, [canHover, later, markBusy, reduced, resetTail, settle, wait]);

  const hideTerm = useCallback(() => setOpen(false), []);
  const showTerm = useCallback(() => {
    setOpen(true);
    if (canHover) later(() => inputRef.current?.focus({ preventScroll: true }), 150);
  }, [canHover, later]);

  const execute = useCallback(
    (raw) => {
      const text = raw.trim();
      const m = matchCommand(text, available);
      markBusy(true);
      setLines((l) => [...l.slice(-MAX_LINES), { id: (idRef.current += 1), kind: 'cmd', text }]);
      setValue('');

      if (m.type === 'help') {
        const rows = [
          ...available.map((c) => ({ kind: 'dim', text: `  ${c.cmd.padEnd(18)}${ui.desc[c.key]}` })),
          { kind: 'dim', text: `  ${REVEAL_ALL.padEnd(18)}${ui.descAll}` },
          { kind: 'dim', text: `  ${'clear'.padEnd(18)}${ui.descClear}` },
        ];
        later(finish, emit([{ kind: 'info', text: ui.helpTitle }, ...rows]) + 60);
      } else if (m.type === 'clear') {
        setLines([]);
        finish();
      } else if (m.type === 'whoami') {
        later(finish, emit([{ kind: 'dim', text: 'visitor' }]) + 60);
      } else if (m.type === 'missing') {
        later(finish, emit([{ kind: 'warn', text: ui.nothing(m.def.file) }]) + 60);
      } else if (m.type === 'unknown') {
        later(
          finish,
          emit([
            { kind: 'err', text: ui.unknown(m.text) },
            { kind: 'info', text: ui.unknownHint },
          ]) + 60,
        );
      } else if (m.type === 'all') {
        const rest = available.map((c) => c.key).filter((k) => !revealedRef.current.includes(k));
        if (rest.length === 0) {
          later(finish, emit([{ kind: 'info', text: ui.allAlready }]) + 60);
        } else {
          // Строки выводятся сразу, а терминал сворачивается и анимация
          // стартует одновременно: история будет ждать его при возврате
          emit(
            [
              { kind: 'dim', text: '[sudo] password for visitor: ********' },
              { kind: 'info', text: ui.allStart },
              { kind: 'ok', text: ui.allDone },
            ],
            0,
            0,
          );
          setOpen(false);
          playUnlock(rest).then(finishUnlock);
        }
      } else if (m.type === 'command') {
        const { def } = m;
        if (revealedRef.current.includes(def.key)) {
          // Уже открыт — просто возвращаем пользователя к нему
          emit([{ kind: 'info', text: ui.already(def.file) }], 0, 0);
          setOpen(false);
          scrollToBlock(def.key).then(() => finishUnlock(def.key));
        } else {
          emit(
            [
              { kind: 'info', text: ui.reading(def.file) },
              { kind: 'ok', text: ui.unlocked(def.file) },
            ],
            0,
            0,
          );
          setOpen(false);
          playUnlock([def.key]).then(finishUnlock);
        }
      } else {
        finish();
      }
    },
    [available, emit, finish, finishUnlock, later, markBusy, playUnlock, scrollToBlock, ui],
  );

  // Подсказка «печатает» команду в строку сама, чтобы пользователь увидел,
  // как это выглядит, а потом выполняет её
  const typeAndRun = useCallback(
    (cmd) => {
      if (busyRef.current) return;
      markBusy(true);
      const step = reduced ? 0 : 26;
      [...cmd].forEach((_, i) => later(() => setValue(cmd.slice(0, i + 1)), i * step));
      later(() => execute(cmd), cmd.length * step + 220);
    },
    [execute, later, markBusy, reduced],
  );

  const onSubmit = (e) => {
    e.preventDefault();
    if (busyRef.current) return;
    const v = value.trim();
    if (v) execute(v);
    else if (nextDef) typeAndRun(nextDef.cmd);
  };

  const onKeyDown = (e) => {
    if (e.key === 'Tab' && !e.shiftKey && nextDef && value !== nextDef.cmd) {
      if (nextDef.cmd.startsWith(value.toLowerCase())) {
        e.preventDefault();
        setValue(nextDef.cmd);
      }
    } else if (e.key === 'Escape' && value) {
      // Esc с текстом в строке очищает её; закрыть страницу можно вторым Esc
      e.preventDefault();
      e.stopPropagation();
      setValue('');
    }
  };

  // ---------- Эффекты ----------

  // Приветствие терминала. Таймеры чистим при размонтировании и при
  // двойном монтировании в StrictMode — строки не задвоятся.
  useEffect(() => {
    if (!entranceReady) return;
    const timerSet = timers.current;
    aliveRef.current = true;
    if (revealedRef.current.length > 0) emit([ui.restored]);
    else emit(ui.boot(available.length));
    return () => {
      aliveRef.current = false;
      timerSet.forEach(clearTimeout);
      timerSet.clear();
    };
    // Только при монтировании: язык и набор команд внутри одной страницы не меняются
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [entranceReady]);

  useEffect(() => {
    consoleMemory.set(storageKey, revealed);
  }, [revealed, storageKey]);

  // Свёрнутый терминал не должен ловить фокус клавиатуры и читаться диктором
  useEffect(() => {
    if (panelRef.current) panelRef.current.inert = !open;
  }, [open, dockEl]);

  // Новая строка в терминале — прокручиваем его вывод вниз. То же при смене
  // высоты самой области: у терминала высота постоянна, а область вывода
  // отдаёт место подсказке (она то в одну строку, то в три).
  useEffect(() => {
    const el = outRef.current;
    if (!el) return undefined;
    const toBottom = () => {
      el.scrollTop = el.scrollHeight;
    };
    toBottom();
    if (typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver(toBottom);
    ro.observe(el);
    return () => ro.disconnect();
  }, [lines, dockEl]);

  // ---------- Содержимое блоков ----------

  const renderBlock = (key, instant) => {
    switch (key) {
      case 'title':
        return (
          <h1 className="pcon__title">
            <DecryptText text={title} reduced={reduced || instant} />
          </h1>
        );
      case 'about':
        return (
          <p className="pcon__about">
            <MatrixText text={pickText(project.description ?? project.short_description, lang)} instant={instant || reduced} />
          </p>
        );
      case 'stack':
        return <StackRide stack={project.stack} instant={instant} reduced={reduced} />;
      case 'facts':
        return <FactsBlock project={project} t={t} ui={cardUi} instant={instant} reduced={reduced} />;
      case 'links':
        return <LinksBlock project={project} />;
      default:
        return null;
    }
  };

  const dirName =
    pickText(project.title, 'en')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-|-$/g, '') || String(slug);

  const terminal = (
    <div className="pterm" role="group" aria-label={ui.aria}>
      <div className="pterm__bar">
        <span className="pterm__dots" aria-hidden="true">
          <i />
          <i />
          <i />
        </span>
        <span className="pterm__title">visitor@portfolio: ~/projects/{dirName}</span>
        <button
          type="button"
          className="pterm__all"
          disabled={!nextDef || busy}
          onClick={() => !busyRef.current && execute(REVEAL_ALL)}
        >
          {ui.showAll}
        </button>
        <button type="button" className="pterm__min" aria-label={ui.hideTerm} onClick={hideTerm}>
          <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none">
            <path d="M6 9l6 6 6-6" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </div>

      <div ref={outRef} className="pterm__out">
        {lines.map((l) => (
          <div key={l.id} className={`pterm__line pterm__line--${l.kind}`}>
            {l.kind === 'cmd' && <span className="pterm__ps">$ </span>}
            {l.text}
          </div>
        ))}
      </div>

      <form className="pterm__form" onSubmit={onSubmit}>
        <label className="pterm__row">
          <span className="pterm__ps">
            <span className="pterm__user">visitor@portfolio:~</span>$
          </span>
          <input
            ref={inputRef}
            className="pterm__input"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={onKeyDown}
            readOnly={busy}
            placeholder={ui.placeholder}
            aria-label={ui.placeholder}
            autoCapitalize="off"
            autoCorrect="off"
            autoComplete="off"
            spellCheck="false"
            enterKeyHint="go"
          />
        </label>
      </form>

      <div className="pterm__hint">
        {nextDef ? (
          <>
            <span className="pterm__hint-label">{ui.hintLabel}</span>
            <button
              type="button"
              className={`pterm__chip${revealed.length === 0 ? ' pterm__chip--pulse' : ''}`}
              disabled={busy}
              onClick={() => typeAndRun(nextDef.cmd)}
            >
              ▸ {nextDef.cmd}
            </button>
            <span className="pterm__hint-desc">— {ui.desc[nextDef.key]}</span>
          </>
        ) : (
          <span className="pterm__done">✓ {ui.allDoneChip}</span>
        )}
        <span className="pterm__keys">{ui.keys}</span>
      </div>
    </div>
  );

  const dock = (
    <div className="pdock" data-open={open}>
      <div ref={panelRef} id="pterm-panel" className="pdock__panel">
        {terminal}
      </div>
      {/* Свёрнутый терминал: полоска со стрелкой, нажатие возвращает его */}
      <button
        type="button"
        className="pdock__bar"
        onClick={showTerm}
        aria-expanded={open}
        aria-controls="pterm-panel"
        aria-label={ui.showTerm}
        aria-hidden={open}
        tabIndex={open ? -1 : 0}
      >
        <span className="pdock__prompt" aria-hidden="true">
          &gt;_
        </span>
        <span className="pdock__label">{ui.bar}</span>
        <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none">
          <path d="M6 15l6-6 6 6" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
    </div>
  );

  return (
    <section className="pcon">
      {dockEl && createPortal(dock, dockEl)}

      <div className="pcon__blocks">
        {available.map((def) =>
          revealed.includes(def.key) ? (
            <article
              key={def.key}
              ref={(el) => {
                blockRefs.current[def.key] = el;
              }}
              className={`pcon__block pcon__block--${def.key}${
                initialRevealed.includes(def.key) ? ' pcon__block--instant' : ''
              }`}
            >
              {renderBlock(def.key, initialRevealed.includes(def.key))}
            </article>
          ) : null,
        )}
      </div>

      {/* Запас прокрутки: любой блок, даже последний и самый короткий,
          можно поставить к верху экрана */}
      <div ref={tailRef} className="pcon__tail" aria-hidden="true" />

      <p className="pcon__sr" aria-live="polite">
        {announce}
      </p>
    </section>
  );
}
