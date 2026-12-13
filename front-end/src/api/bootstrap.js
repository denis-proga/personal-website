import { getPortfolio } from './endpoints.js';
import { getPublishedPortfolio } from './publishedPortfolio.js';
import snapshot from './portfolio-snapshot.json';
const KEY = 'deniscodes.portfolio.v1';
const valid = d => d && Array.isArray(d.stacks) && d.stacks.length && Array.isArray(d.projects) && d.projects.length && d.stacks.every(s => s && s.id != null && typeof s.name === 'string') && d.projects.every(p => p && p.id != null && typeof p.slug === 'string' && p.title && p.description && Array.isArray(p.stack) && Array.isArray(p.gallery));
const readCache = () => { try { return JSON.parse(localStorage.getItem(KEY)); } catch { return null; } };
const save = data => { try { localStorage.setItem(KEY, JSON.stringify({ data, time: Date.now() })); } catch {} };
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
export async function startPortfolio(mount) {
  let mounted = false, running = false;
  const slug = location.pathname.match(/^\/projects\/([^/]+)\/?$/)?.[1];
  const matches = d => !slug || d.projects.some(p => encodeURIComponent(String(p.slug ?? p.id)) === slug || String(p.slug ?? p.id) === slug);
  const cache = readCache();
  const candidates = [cache, snapshot].filter(x => valid(x?.data)).sort((a,b) => b.time-a.time);
  const open = data => { if (!mounted) { mounted = true; mount(data); } };
  const button = document.getElementById('boot-retry');
  const status = document.getElementById('boot-status');
  const lang = (localStorageSafe('i18nextLng') || navigator.language || 'en').slice(0,2);
  const copy = ({ru:['Подключаемся к серверу…','Сервер пока недоступен. Можно повторить подключение.','Повторить'],uk:['Підключаємося до сервера…','Сервер поки недоступний. Спробуйте ще раз.','Повторити'],es:['Conectando al servidor…','Servidor temporalmente no disponible. Inténtalo de nuevo.','Reintentar'],de:['Verbindung zum Server…','Server vorübergehend nicht verfügbar.','Erneut versuchen'],en:['Connecting to server…','Server temporarily unavailable. Please retry.','Retry']})[lang] || ['Connecting to server…','Server temporarily unavailable. Please retry.','Retry'];
  if(button) button.textContent=copy[2];
  async function refresh() {
    if(running) return; running=true;
    if(button) button.hidden=true;
    if(status) status.textContent=copy[0];
    try {
      for(let attempt=0;attempt<3;attempt++) {
        const controller=new AbortController();
        const timer=setTimeout(()=>controller.abort(),90000);
        try { const data=await getPortfolio(controller.signal); if(!valid(data)) throw new Error('Invalid data'); save(data); open(data); return; }
        catch { if(attempt<2) await pause(3000*(attempt+1)); }
        finally { clearTimeout(timer); }
      }
      if(!mounted && candidates.length) open(candidates[0].data);
      if(!mounted) { if(status) status.textContent=copy[1]; if(button) button.hidden=false; }
    } finally { running=false; }
  }
  if(button) button.onclick=refresh;
  // The live API can win if it is already awake. Give the public snapshot a
  // short head start over browser/build fallbacks before mounting React.
  refresh();
  const published = await getPublishedPortfolio();
  if (!mounted && valid(published) && matches(published)) {
    save(published);
    open(published);
  }
  const ready = candidates.find(({ data }) => matches(data));
  if (ready) open(ready.data);
  if (!mounted && candidates.length) {
    setTimeout(() => open(candidates[0].data), 12000);
  }
  window.addEventListener('online',refresh);
  let last=Date.now();
  document.addEventListener('visibilitychange',()=>{if(!document.hidden && Date.now()-last>300000){last=Date.now();refresh();}});
}
function localStorageSafe(key){try{return localStorage.getItem(key)}catch{return null}}
