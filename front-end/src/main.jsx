import React, { Suspense } from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { setInitialData } from './api/initialData.js';
import { dismissStartupLoader } from './utils/startupLoader.js';
import RouteMotion from './components/RouteMotion/RouteMotion.jsx';
import './i18n/i18n.js';
import './styles/variables.css';
import './styles/global.css';

// A resource exposes its resolved component synchronously after preload.
// This avoids even a single Suspense fallback frame during the route swap.
function routeResource(loader) {
  let resolved, pending;
  function preload() {
    if (resolved) return Promise.resolve(resolved);
    if (!pending) pending = loader().then(module => {
      resolved = module.default;
      return resolved;
    }).catch(error => { pending = undefined; throw error; });
    return pending;
  }
  function Component(props) {
    if (!resolved) throw preload();
    return <React.Fragment>{React.createElement(resolved, props)}</React.Fragment>;
  }
  return { Component, preload };
}

// Only portfolio routes need the homepage scene and stack/project bootstrap.
const app = routeResource(async () => {
  const [module] = await Promise.all([
    import('./App.jsx'),
    import('./api/bootstrap.js').then(({ startPortfolio }) => new Promise(resolve => {
      startPortfolio(data => { setInitialData(data); resolve(); });
    })),
  ]);
  return module;
});
const resume = routeResource(() => import('./pages/Resume/ResumePage.jsx'));
const it = routeResource(() => import('./pages/ITDesk/ITPage.jsx'));
const lessons = routeResource(() => import('./pages/Lessons/LessonsPage.jsx'));
const cabinet = routeResource(() => import('./pages/ClientCabinet/ClientCabinet.jsx'));
const documents = routeResource(() => import('./pages/Documents/DocumentsPage.jsx'));
const project = routeResource(() => import('./pages/Project/ProjectPage.jsx'));
const { Component: App } = app;
const { Component: ResumePage } = resume;
const { Component: ITPage } = it;
const { Component: LessonsPage } = lessons;
const { Component: ClientCabinet } = cabinet;
const { Component: DocumentsPage } = documents;
const { Component: ProjectPage } = project;

function preloadPage(pathname) {
  const path = pathname.replace(/\/$/, '') || '/';
  if (path.startsWith('/projects/')) return Promise.all([app.preload(), project.preload()]);
  const resource = ({ '/': app, '/resume': resume, '/it': it, '/lessons': lessons, '/account': cabinet, '/it/account': cabinet, '/lessons/account': cabinet, '/documents': documents })[path];
  return resource ? resource.preload() : Promise.reject(new Error('Unknown route'));
}

// Intro owns the initial loader; direct routes retain their mount -> fade.
function Mounted({ children }) {
  React.useEffect(() => {
    if (!document.querySelector('.intro-animation')) dismissStartupLoader();
  }, []);
  return children;
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter>
      <Suspense fallback={null}>
        <Mounted>
          <RouteMotion preload={preloadPage}>
            {location => <Routes location={location}>
              <Route path="/it" element={<ITPage />} />
              <Route path="/lessons" element={<LessonsPage />} />
              <Route path="/account" element={<ClientCabinet />} />
              <Route path="/it/account" element={<ClientCabinet scope="it" />} />
              <Route path="/lessons/account" element={<ClientCabinet scope="lessons" />} />
              <Route path="/documents" element={<DocumentsPage />} />
              <Route path="/resume" element={<ResumePage />} />
              <Route path="/" element={<App />}>
                <Route path="projects/:slug" element={<ProjectPage />} />
              </Route>
            </Routes>}
          </RouteMotion>
        </Mounted>
      </Suspense>
    </BrowserRouter>
  </React.StrictMode>
);
