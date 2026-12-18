// Only use for read-only requests. Never replay a mutation or a request that
// may have created a booking, inquiry or email.
const retryDelays = [3000, 7000, 15000, 30000, 25000];

export function isTransientReadError(error) {
  if (error?.code === 'ERR_CANCELED' || error?.name === 'AbortError') return false;
  const status = error?.response?.status;
  if (status != null) return [408, 500, 502, 503, 504].includes(status);
  return ['ERR_NETWORK', 'ECONNABORTED', 'ETIMEDOUT'].includes(error?.code);
}

function pause(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) { reject(new DOMException('Aborted', 'AbortError')); return; }
    const timer = setTimeout(() => { signal?.removeEventListener('abort', abort); resolve(); }, ms);
    function abort() { clearTimeout(timer); reject(new DOMException('Aborted', 'AbortError')); }
    signal?.addEventListener('abort', abort, { once: true });
  });
}

// Render cold starts can last more than 50 seconds. Bound the total waiting
// time, including individual requests, and stop immediately when navigating.
export async function retryRead(read, { signal, budget = 100000, timeout = 65000,
  delays = retryDelays, wait = pause, now = Date.now } = {}) {
  const end = now() + budget;
  for (let attempt = 0; ; attempt++) {
    if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
    const remaining = end - now();
    if (remaining <= 0) throw new Error('Read deadline exceeded');
    try {
      return await read({ signal, timeout: Math.min(timeout, remaining) });
    } catch (error) {
      const delay = delays[attempt];
      if (signal?.aborted || !isTransientReadError(error) || delay == null || end - now() <= delay) throw error;
      await wait(delay, signal);
    }
  }
}
