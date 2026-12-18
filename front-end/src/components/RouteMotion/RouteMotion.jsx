import { useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { useLocation, useNavigationType } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { RouteMotionContext } from '../../context/RouteMotionContext.jsx';
import './RouteMotion.css';

const sameEntry = (a, b) => a.key === b.key && a.pathname === b.pathname && a.search === b.search && a.hash === b.hash;
const portfolioPath = path => path === '/' || path.startsWith('/projects/');
const prefersReduced = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function veilFade(veil, from, to, duration) {
  if (!veil.animate || document.hidden) { veil.style.opacity = String(to); return; }
  const animation = veil.animate([{ opacity: from }, { opacity: to }], { duration, easing: 'ease-in-out', fill: 'forwards' });
  await Promise.race([animation.finished.catch(() => {}), delay(duration + 120)]);
  veil.style.opacity = String(to);
  animation.cancel();
}

// Portable fallback: the same dark fade-through, without scaling the live
// layout. Snapshot support is not universal; never interfere with scroll pins.
async function fadeThrough(commit) {
  if (document.hidden || prefersReduced()) { commit(); return; }
  const veil = document.createElement('div');
  veil.className = 'route-motion-veil';
  veil.setAttribute('aria-hidden', 'true');
  document.body.appendChild(veil);
  try {
    await veilFade(veil, 0, 1, 229);
    commit();
    await veilFade(veil, 1, 0, 291);
  } finally { veil.remove(); }
}

async function cinematicDepth(commit) {
  if (prefersReduced() || document.hidden) { commit(); return; }
  // Avoid allocating two viewport textures on very constrained hardware.
  const constrained = (navigator.deviceMemory ?? 8) <= 2 || (navigator.hardwareConcurrency ?? 8) <= 2;
  if (!document.startViewTransition || constrained) { await fadeThrough(commit); return; }
  let committed = false;
  const update = () => {
    if (committed) return;
    committed = true;
    commit();
  };
  let transition;
  try {
    transition = document.startViewTransition(update);
    // ready can reject for an interrupted snapshot (resize/background tab).
    transition.ready.catch(() => {});
    await transition.updateCallbackDone;
    await transition.finished;
  } catch {
    // If the browser skipped capture before the callback, use the fade rather
    // than leaving the address and the displayed page permanently mismatched.
    if (!committed) await fadeThrough(update);
  } finally { if (!committed) update(); }
}

const failureCopy = {
  en: ['Could not open this page.', 'Retry'], ru: ['Не удалось открыть страницу.', 'Повторить'],
  uk: ['Не вдалося відкрити сторінку.', 'Повторити'], es: ['No se pudo abrir la página.', 'Reintentar'],
  de: ['Die Seite konnte nicht geöffnet werden.', 'Erneut versuchen'],
};

export default function RouteMotion({ preload, children }) {
  const { i18n } = useTranslation();
  const location = useLocation();
  const action = useNavigationType();
  const [view, setView] = useState({ location, entered: true, internal: false });
  const [failed, setFailed] = useState(false);
  const current = useRef(view);
  const desired = useRef({ location, action });
  const positions = useRef(new Map());
  const running = useRef(false);
  const alive = useRef(true);
  const wake = useRef(null);

  function update(next) {
    current.current = next;
    flushSync(() => setView(next));
  }

  async function drive() {
    if (running.current || !alive.current) return;
    running.current = true;
    try {
      while (alive.current && !sameEntry(current.current.location, desired.current.location)) {
        const target = desired.current;
        const previous = current.current.location;
        // Query/hash changes are not page changes; preserve ordinary anchors.
        if (previous.pathname === target.location.pathname) {
          update({ ...current.current, location: target.location });
          continue;
        }
        document.getElementById('root')?.setAttribute('aria-busy', 'true');
        let timer;
        let result;
        try {
          // Keep the old page fully visible while the destination's chunks are
          // fetched. Another navigation invalidates the pending request.
          result = await Promise.race([
            preload(target.location.pathname).then(() => 'ready', () => 'error'),
            new Promise(resolve => { wake.current = () => resolve('superseded'); }),
            new Promise(resolve => { timer = setTimeout(() => resolve('error'), 15000); }),
          ]);
        } finally { clearTimeout(timer); wake.current = null; }
        if (!alive.current) return;
        if (result === 'superseded' || target !== desired.current) continue;
        if (result !== 'ready') { setFailed(true); return; }

        const html = document.documentElement;
        function blockScroll(event) { if (event.cancelable) event.preventDefault(); }
        function blockScrollKey(event) {
          if ([' ', 'PageUp', 'PageDown', 'Home', 'End', 'ArrowUp', 'ArrowDown'].includes(event.key)) event.preventDefault();
        }
        html.dataset.routeMotion = 'leaving';
        window.addEventListener('wheel', blockScroll, { passive: false, capture: true });
        window.addEventListener('touchmove', blockScroll, { passive: false, capture: true });
        window.addEventListener('keydown', blockScrollKey, true);
        try {
          await cinematicDepth(() => {
            if (!alive.current || target !== desired.current) return;
            const old = current.current.location;
            positions.current.set(old.key, window.scrollY);
            // Preserve the live homepage when the nested project overlay opens
            // or closes. Its body lock, pin positions and focus stay intact.
            const samePortfolio = portfolioPath(old.pathname) && portfolioPath(target.location.pathname);
            html.dataset.routeMotion = 'entering';
            update({ location: target.location, entered: false, internal: true });
            if (!samePortfolio) {
              const y = target.action === 'POP' ? (positions.current.get(target.location.key) || 0) : 0;
              window.scrollTo({ top: y, left: 0, behavior: 'instant' });
            }
          });
        } finally {
          delete html.dataset.routeMotion;
          window.removeEventListener('wheel', blockScroll, true);
          window.removeEventListener('touchmove', blockScroll, true);
          window.removeEventListener('keydown', blockScrollKey, true);
          if (alive.current && !current.current.entered) update({ ...current.current, entered: true });
        }
      }
    } catch {
      if (alive.current) setFailed(true);
    } finally {
      running.current = false;
      document.getElementById('root')?.removeAttribute('aria-busy');
    }
  }

  useEffect(() => {
    alive.current = true;
    const previous = window.history.scrollRestoration;
    window.history.scrollRestoration = 'manual';
    return () => {
      alive.current = false;
      wake.current?.();
      window.history.scrollRestoration = previous;
    };
  }, []);

  useEffect(() => {
    desired.current = { location, action };
    setFailed(false);
    wake.current?.();
    // flushSync must run outside React's effect/commit lifecycle.
    queueMicrotask(drive);
  }, [location, action]);

  const lang = (i18n.resolvedLanguage || i18n.language || 'en').slice(0, 2);
  const [message, retry] = failureCopy[lang] || failureCopy.en;
  return (
    <RouteMotionContext.Provider value={{ entered: view.entered, internal: view.internal }}>
      {children(view.location)}
      {failed && <div className="route-motion-error" role="alert">{message}<button type="button" onClick={() => window.location.reload()}>{retry}</button></div>}
    </RouteMotionContext.Provider>
  );
}
