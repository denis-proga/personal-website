// import axios from 'axios';
//
// // В dev proxy настроен в vite.config.js -> /api идёт на 127.0.0.1:8000
// // В проде поменять baseURL на реальный домен бэкенда.
// const apiClient = axios.create({
//   baseURL: '/api/',
//   withCredentials: true, // нужно для Django SessionAuthentication
// });
//
// export default apiClient;
//
import axios from 'axios';

// В dev прокси настроен в vite.config.js -> /api идёт на 127.0.0.1:8000
// В проде baseURL берётся из переменной окружения VITE_API_URL
const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/` : '/api/',
  withCredentials: true, // нужно для Django SessionAuthentication
});

// Private account data is never written here. A non-identifying signal lets
// another tab discard an already-rendered account when the session changes.
export const clientSessionChangeKey = 'dc:client-session-changed';
apiClient.interceptors.response.use(response => {
  if (response.config.method === 'post' &&
      ['lessons/verify/', 'lessons/logout/'].includes(response.config.url)) {
    try { localStorage.setItem(clientSessionChangeKey, String(Date.now()) + ':' + Math.random()); }
    catch { /* Storage may be disabled; cabinet rechecks on tab restoration. */ }
  }
  return response;
});

export default apiClient;
