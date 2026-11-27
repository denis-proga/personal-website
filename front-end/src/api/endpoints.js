import apiClient from './client.js';

// Бэк отдаёт данные в своей, естественной для Django форме (snake_case,
// git_url вместо github_url, ai_type с другими значениями и т.д.) —
// адаптеры ниже в ОДНОМ месте приводят их к форме, которую ждут
// компоненты. Так сериализатор остаётся чистым и идиоматичным для Django,
// а компоненты не знают о том, что вообще существует Django-именование.

import { adaptStack, adaptProject, normalize } from './portfolioData.mjs';
export const getProjects = () => apiClient.get('projects/').then(res => res.data.map(adaptProject));
export const getStacks = () => apiClient.get('stacks/').then(res => res.data.map(adaptStack));
export async function getPortfolio(signal) {
  const [s,p] = await Promise.all(['stacks/', 'projects/'].map(path => apiClient.get(path, { signal, timeout: 90000 })));
  return normalize(s.data,p.data);
}
