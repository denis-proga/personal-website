import apiClient from '../../api/client';
import resilientGet from '../../api/resilientGet';

export function loadResume(language, signal) {
  return resilientGet('resume/', {
    params: { lang: language },
    signal,
  }, data => {
    if (data?.available === false) return null;
    if (data?.available !== true || !Array.isArray(data.sections)) {
      throw new Error('Invalid résumé data');
    }
    return data;
  });
}

export function resumeAsset(asset, language) {
  return apiClient.getUri({
    url: `resume/${asset}/`,
    params: language ? { lang: language } : undefined,
  });
}


export function loadResumePhoto(signal) {
  return resilientGet('resume/photo/', { responseType: 'blob', signal, timeout: 10000 });
}
