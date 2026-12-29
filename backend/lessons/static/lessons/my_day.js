// A page kept open on the phone must not show an old day or a cancelled visit.
(() => {
  const opened = Date.now();
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && Date.now() - opened > 60000 && navigator.onLine) location.reload();
  });
})();
