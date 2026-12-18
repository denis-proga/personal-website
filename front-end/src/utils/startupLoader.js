// The HTML loader is shared by the entry routes. A home-page intro owns its
// handoff until the first WebGL frame has been rendered. All other entry routes
// retain the existing mount -> fade behaviour.
const dismissals = new WeakMap();

export function dismissStartupLoader() {
  const loader = document.getElementById('app-loader');
  if (!loader) return Promise.resolve();
  const existing = dismissals.get(loader);
  if (existing) return existing;

  const promise = new Promise(resolve => {
    let timer;
    function done(event) {
      if (event && (event.target !== loader || event.propertyName !== 'opacity')) return;
      clearTimeout(timer);
      loader.removeEventListener('transitionend', done);
      loader.remove();
      resolve();
    }
    loader.addEventListener('transitionend', done);
    // Fallback if the browser doesn't emit a transitionend event.
    timer = setTimeout(done, 550);
    loader.classList.add('is-done');
  });
  dismissals.set(loader, promise);
  return promise;
}
