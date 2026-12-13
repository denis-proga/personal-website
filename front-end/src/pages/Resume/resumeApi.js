import apiClient from '../../api/client';

export function loadResume(language, signal) {
  return apiClient.get('resume/', {
    params: { lang: language },
    signal,
    timeout: 60000,
  }).then(({ data }) => {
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
  return apiClient.get('resume/photo/', { responseType: 'blob', signal, timeout: 10000 })
    .then(({ data }) => data);
}
