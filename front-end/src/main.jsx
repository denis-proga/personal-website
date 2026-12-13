import React, { lazy, Suspense } from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { startPortfolio } from './api/bootstrap.js';
import { setInitialData } from './api/initialData.js';
import './i18n/i18n.js';
import './styles/variables.css';
import './styles/global.css';

// Страница резюме со своим терминалом, лупой и пергаментом не нужна тем,
// кто пришёл на главную, — а таких большинство. При обычном import её код
// лежал в общем бандле и парсился при каждом заходе на сайт. Теперь
// подгружается только при переходе на /resume.
const loadApp = () => import('./App.jsx');
const App = lazy(loadApp);
const ResumePage = lazy(() => import('./pages/Resume/ResumePage.jsx'));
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

function render() {
  ReactDOM.createRoot(document.getElementById('root')).render(
    <React.StrictMode>
      <BrowserRouter>
        {/* fallback пустой: главная грузится обычным импортом и появляется
            сразу, а ожидание видно только при переходе на резюме — там оно
            занимает доли секунды */}
        <Suspense fallback={null}>
          <Mounted><Routes>
            <Route path="/documents" element={<DocumentsPage />} />
            <Route path="/" element={<App />}>
              <Route path="projects/:slug" element={<ProjectPage />} />
            </Route>
            <Route path="/resume" element={<ResumePage />} />
          </Routes></Mounted>
        </Suspense>
      </BrowserRouter>
    </React.StrictMode>
  );

  // Даём React дорисовать первый кадр, иначе заставка исчезнет на мгновение
  // раньше, чем появится контент, и мелькнёт пустой фон

}

if (/^\/documents\/?$/i.test(window.location.pathname)) {
  render();
} else {
  loadApp().catch(() => {}); // Load the home bundle alongside the API bootstrapping.
  startPortfolio(data => { setInitialData(data); render(); });
}
