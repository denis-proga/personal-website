import React, { lazy, Suspense } from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { setInitialData } from './api/initialData.js';
import './i18n/i18n.js';
import './styles/variables.css';
import './styles/global.css';

// Only portfolio routes need the homepage scene and its stack/project bootstrap.
const App = lazy(async () => {
  const [module] = await Promise.all([
    import('./App.jsx'),
    import('./api/bootstrap.js').then(({ startPortfolio }) => new Promise(resolve => {
      startPortfolio(data => {
        setInitialData(data);
        resolve();
      });
    })),
  ]);
  return module;
});
const ResumePage = lazy(() => import('./pages/Resume/ResumePage.jsx'));
const ITPage = lazy(() => import('./pages/ITDesk/ITPage.jsx'));
const LessonsPage = lazy(() => import('./pages/Lessons/LessonsPage.jsx'));
const DocumentsPage = lazy(() => import('./pages/Documents/DocumentsPage.jsx'));
const ProjectPage = lazy(() => import('./pages/Project/ProjectPage.jsx'));

// Заставка живёт в index.html и показывается ещё до загрузки бандла.
// Снимаем её только когда React смонтирован, с короткой растворяющей
// анимацией, чтобы переход не был резким.
function hideLoader() {
  const loader = document.getElementById('app-loader');
  if (!loader) return;
  loader.classList.add('is-done');
  setTimeout(() => loader.remove(), 500);
}

function Mounted({ children }) {
  React.useEffect(() => { hideLoader(); }, []);
  return children;
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter>
      <Suspense fallback={null}>
        <Mounted>
          <Routes>
            <Route path="/it" element={<ITPage />} />
            <Route path="/lessons" element={<LessonsPage />} />
            <Route path="/documents" element={<DocumentsPage />} />
            <Route path="/resume" element={<ResumePage />} />
            <Route path="/" element={<App />}>
              <Route path="projects/:slug" element={<ProjectPage />} />
            </Route>
          </Routes>
        </Mounted>
      </Suspense>
    </BrowserRouter>
  </React.StrictMode>
);
