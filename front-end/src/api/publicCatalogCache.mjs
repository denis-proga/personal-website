// Explicitly allowlist public catalogue fields. Never persist sessions, CSRF,
// reviews, lesson bookings, appointment times, documents or bank details.
const prefix = 'deniscodes.catalog.v1.';
const maxAge = 24 * 60 * 60 * 1000;

export function projectCatalog(kind, data) {
  if (kind === 'lessons') return { directions: data.directions.map(d => ({
    id: d.id, source: d.source, target: d.target, intro: d.intro,
    exercises: [],
  })) };
  if (kind === 'it') return {
    page: data.page && { heading: data.page.heading, introduction: data.page.introduction, area: data.page.area },
    services: data.services.map(s => ({
      id: s.id, title: s.title, audience: s.audience, skills: [...s.skills],
      examples: s.examples.map(p => ({ title: p.title, slug: p.slug })),
    })),
    cases: data.cases.map(p => ({ title: p.title, slug: p.slug, description: p.description })),
  };
  throw new Error('Unknown catalogue');
}
export function readPublicCatalogRecord(kind, language = '', storage, now = Date.now()) {
  try {
    const record = JSON.parse((storage ?? globalThis.localStorage).getItem(prefix + kind + '.' + language));
    if (!record || !Number.isFinite(record.time) || record.time > now || now - record.time > maxAge) return null;
    return { time: record.time, data: projectCatalog(kind, record.data) };
  } catch { return null; }
}
export function readPublicCatalog(kind, language = '', storage, now = Date.now()) {
  return readPublicCatalogRecord(kind, language, storage, now)?.data ?? null;
}
export function savePublicCatalog(kind, language, data, storage) {
  try {
    (storage ?? globalThis.localStorage).setItem(prefix + kind + '.' + language, JSON.stringify({ time: Date.now(), data: projectCatalog(kind, data) }));
  } catch { /* Storage is optional. */ }
}
export function clearPublicCatalog(kind, language = '') {
  try { localStorage.removeItem(prefix + kind + '.' + language); } catch { /* Storage is optional. */ }
}
