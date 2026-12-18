import { projectCatalog } from './publicCatalogCache.mjs';

const languages = new Set(['ru', 'uk', 'en', 'es', 'de']);
const str = value => typeof value === 'string';
const list = (value, predicate) => Array.isArray(value) && value.every(predicate);
const id = value => Number.isSafeInteger(value) && value > 0;
const project = value => value && str(value.title) && str(value.slug);

// Resolve the sibling raw file from the already configured, versionless
// portfolio snapshot URL. No separate environment variable or credentials.
export function catalogueUrl(configured, base = globalThis.location?.href) {
  if (!configured) return null;
  try {
    const url = new URL(configured, base);
    if (url.protocol !== 'https:' && !(url.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(url.hostname))) return null;
    if (url.username || url.password || !url.pathname.endsWith('/portfolio-data-v1.json')) return null;
    url.pathname = url.pathname.replace(/portfolio-data-v1\.json$/, 'portfolio-catalogues-v1.json');
    url.search = ''; url.hash = '';
    return url.href;
  } catch { return null; }
}

export function parsePublishedCatalogue(payload, kind, language, now = Date.now()) {
  if (payload?.version !== 1 || !Number.isSafeInteger(payload.publishedAt)
      || payload.publishedAt <= 0 || payload.publishedAt > now + 300000) return null;
  let data;
  if (kind === 'lessons') {
    data = payload.lessons;
    if (!list(data?.directions, d => d && id(d.id) && languages.has(d.source)
        && languages.has(d.target) && d.source !== d.target && str(d.intro))) return null;
  } else if (kind === 'it' && languages.has(language)) {
    data = payload.it?.[language];
    if (!data || !(data.page === null || (data.page && ['heading', 'introduction', 'area'].every(key => str(data.page[key]))))
        || !list(data.services, s => s && id(s.id) && str(s.title)
            && ['home', 'business', 'both'].includes(s.audience) && list(s.skills, str) && list(s.examples, project))
        || !list(data.cases, p => project(p) && str(p.description))) return null;
  } else return null;
  // Reapply the same explicit allowlist as the browser cache. Never trust a
  // public CDN document as a source of slots, sessions or write permissions.
  return { time: payload.publishedAt, data: projectCatalog(kind, data) };
}

export function preferPublishedCatalogue(local, published) {
  return published && (!local || published.time >= local.time) ? published : local;
}

export async function getPublishedCatalogue(kind, language, signal, {
  configured = import.meta.env?.VITE_PORTFOLIO_SNAPSHOT_URL,
  fetcher = globalThis.fetch,
  timeout = 3000,
} = {}) {
  const url = catalogueUrl(configured);
  if (!url || signal?.aborted) return null;
  const controller = new AbortController();
  const abort = () => controller.abort();
  signal?.addEventListener('abort', abort, { once: true });
  const timer = setTimeout(abort, timeout);
  try {
    const response = await fetcher(url, { signal: controller.signal, credentials: 'omit', cache: 'no-store' });
    if (!response.ok || controller.signal.aborted) return null;
    const payload = await response.json();
    if (controller.signal.aborted) return null;
    return parsePublishedCatalogue(payload, kind, language);
  } catch { return null; }
  finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', abort);
  }
}
