// Paint/composite the lightweight HTML loader before evaluating the React,
// i18n and Three.js dependency graphs. Keep this entry dependency-free.
function waitForLoaderPaint() {
  if (document.hidden) return Promise.resolve();
  return new Promise(resolve => {
    let first = 0, second = 0, timeout = 0, observer;
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timeout);
      cancelAnimationFrame(first);
      cancelAnimationFrame(second);
      observer?.disconnect();
      document.removeEventListener('visibilitychange', onVisibility);
      resolve();
    };
    const onVisibility = () => { if (document.hidden) finish(); };
    document.addEventListener('visibilitychange', onVisibility);
    // Two RAF callbacks alone do not guarantee that the first contentful
    // paint has actually reached the screen (e.g. while Chromium starts up).
    // Observe the paint when supported, otherwise yield through two frames.
    let observePaint = false;
    if (typeof PerformanceObserver !== 'undefined' && PerformanceObserver.supportedEntryTypes?.includes('paint')) {
      try {
        observer = new PerformanceObserver(list => {
          if (list.getEntriesByName('first-contentful-paint').length) finish();
        });
        observer.observe({ type: 'paint', buffered: true });
        observePaint = true;
      } catch { observer?.disconnect(); }
    }
    first = requestAnimationFrame(() => {
      second = requestAnimationFrame(() => {
        if (!observePaint || performance.getEntriesByName('first-contentful-paint').length) finish();
      });
    });
    // Browsers without paint reporting and temporarily throttled tabs must
    // still load the app. No arbitrary delay on the successful paint path.
    timeout = setTimeout(finish, 350);
  });
}

function startupFailed() {
  let language;
  try { language = localStorage.getItem('i18nextLng'); } catch {}
  const lang = (language || navigator.language || 'en').slice(0, 2);
  const [message, retry] = ({
    en: ['Could not load the portfolio. Please retry.', 'Retry'],
    ru: ['Не удалось загрузить портфолио. Попробуйте ещё раз.', 'Повторить'],
    uk: ['Не вдалося завантажити портфоліо. Спробуйте ще раз.', 'Повторити'],
    es: ['No se pudo cargar el portfolio. Inténtalo de nuevo.', 'Reintentar'],
    de: ['Portfolio konnte nicht geladen werden. Erneut versuchen.', 'Erneut versuchen'],
  })[lang] || ['Could not load the portfolio. Please retry.', 'Retry'];
  const status = document.getElementById('boot-status');
  const button = document.getElementById('boot-retry');
  if (status) status.textContent = message;
  if (button) {
    button.textContent = retry;
    button.hidden = false;
    button.onclick = () => location.reload();
  }
}

waitForLoaderPaint().then(() => {
  performance.mark('portfolio:app-start');
  return import('./main.jsx');
}).catch(startupFailed);
