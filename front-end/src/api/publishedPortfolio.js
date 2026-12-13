import { normalize } from './portfolioData.mjs';

export async function getPublishedPortfolio() {
  const url = import.meta.env.VITE_PORTFOLIO_SNAPSHOT_URL;
  if (!url) return null;

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 1200);
  try {
    const response = await fetch(url, { signal: controller.signal, cache: 'no-store' });
    if (!response.ok) return null;
    const { version, stacks, projects } = await response.json();
    return version === 1 ? normalize(stacks, projects) : null;
  } catch {
    return null;
  } finally {
    clearTimeout(timeout);
  }
}
