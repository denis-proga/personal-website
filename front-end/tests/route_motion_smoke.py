"""Client navigation, real compositor transition, and older-browser fallback.
Only loopback resources and synthetic API responses, never production writes.
"""
import os, time
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

base=os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1','localhost')
payloads={
 '/api/resume/':{'available':True,'language':'en','name':'Test résumé','role':'Developer','location':'Sabadell','hasPhoto':False,'sections':[{'id':1,'heading':'Skills','column':'left','layout':'tags','entries':[{'id':1,'title':'Django'}]}]},
 '/api/documents/':[{'id':1,'title':'Test diploma','type':'image/png'}],
 '/api/support/':{'phone':'+34000000000','message':'Support message'},
 '/api/lessons/':{'directions':[{'id':1,'source':'en','target':'es','intro':'Lesson test','exercises':[]}],'slots':[],'reviews':[]},
 '/api/lessons/session/':{'csrf':'fakecsrf','email':'','bookings':[]},
 '/api/it/':{'services':[{'id':1,'title':'IT service','audience':'both','skills':['Networking'],'examples':[]}],'page':None,'cases':[],'slots':[],'reviews':[],'languages':['en'],'csrf':'fakecsrf'},
 '/api/it/mine/':{'email':'','items':[]},
}
observer="""() => {
 window.motionTest = { token:Math.random(), starts:0, endings:0, samples:[], blank:[], setup:[], entryStyles:[], resumeMasks:[], seen:false };
 const rec=window.motionTest;
 const native=document.startViewTransition?.bind(document);
 if (native) document.startViewTransition=callback=>{
   rec.starts++;
   const transition=native(callback);
   transition.ready.then(()=>rec.setup.push(document.getAnimations().map(a=>a.animationName))).catch(()=>{});
   transition.finished.then(()=>rec.endings++).catch(()=>{});
   return transition;
 };
 let last='';
 const observe=()=>{
   const phase=document.documentElement.dataset.routeMotion || '';
   const screen=document.querySelector('.project-page')?'project':document.querySelector('.resume-page')?'resume':document.querySelector('.documents-page')?'documents':document.querySelector('.lessons-page')?'lessons':document.querySelector('.it-page')?'it':document.querySelector('.site-content--visible')?'home':'';
   if (screen) rec.seen=true;
   if (rec.seen && !screen && !document.getElementById('app-loader')) rec.blank.push(phase);
   if (phase==='entering' && screen==='resume') {
     const mask=document.querySelector('.paper-sheet')?.style.maskImage;
     if (mask && !rec.resumeMasks.includes(mask)) rec.resumeMasks.push(mask);
   }
   const state=phase+':'+screen;
   if (state !== last) {
     rec.samples.push(state);last=state;
     if (phase==='entering' && screen==='it') rec.entryStyles.push(getComputedStyle(document.querySelector('.it-art')).animationPlayState);
   }
 };
 new MutationObserver(observe).observe(document,{subtree:true,childList:true,attributes:true,attributeFilter:['data-route-motion','class']});
}"""

def make_page(browser, viewport, fallback=False, reduced=False):
 ctx=browser.new_context(viewport=viewport,reduced_motion='reduce' if reduced else 'no-preference')
 ctx.add_init_script("localStorage.setItem('i18nextLng','en');localStorage.setItem('theme','dark');Object.defineProperty(navigator,'hardwareConcurrency',{value:8});Object.defineProperty(navigator,'deviceMemory',{value:8})")
 if fallback: ctx.add_init_script("document.startViewTransition=undefined")
 ctx.add_init_script(f'({observer})()')
 ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
 def api(r):
  path=urlparse(r.request.url).path
  assert r.request.method=='GET',r.request.method
  data=payloads.get(path)
  r.fulfill(status=200 if data is not None else 503,json=data if data is not None else {})
 ctx.route('**/api/**',api)
 page=ctx.new_page(); errors=[]
 page.on('pageerror',lambda e:errors.append(str(e)))
 return ctx,page,errors

def settled(page, selector):
 page.locator(selector).first.wait_for(timeout=25000)
 page.wait_for_function("!document.documentElement.dataset.routeMotion && !document.getElementById('root')?.hasAttribute('aria-busy')",timeout=25000)
 assert page.locator('.route-motion-veil').count()==0
 assert page.locator('#app-loader').count()==0

def click(page, selector, target):
 page.locator(selector).first.click();settled(page,target)

with sync_playwright() as p:
 browser=p.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),args=['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
 ctx,page,errors=make_page(browser,{'width':1440,'height':900})
 page.goto(base+'/?skipIntro=1',wait_until='domcontentloaded');page.locator('#app-loader').wait_for(state='detached',timeout=20000);settled(page,'.site-content--visible')
 token=page.evaluate('motionTest.token')
 page.locator('.skull-animation__canvas').wait_for(timeout=20000)
 # Delayed module: the previous page must remain mounted until it is ready.
 def slow_chunk(r):time.sleep(.7);r.continue_()
 ctx.route('**/assets/ITPage-*.js',slow_chunk)
 click(page,'.about-service-links a[href="/it"]','.it-page')
 data=page.evaluate('motionTest')
 assert data['token']==token and data['starts']==data['endings']==1,data
 assert 'leaving:home' in data['samples'] and 'entering:it' in data['samples'],data
 assert any('route-depth-out' in x and 'route-depth-in' in x for x in data['setup']),data
 assert not data['blank'],data
 assert data['entryStyles']==['paused'],data
 print('native cinematic: old view stays mounted, real depth keyframes, no reload',flush=True)
 click(page,'.it-page footer a[href="/lessons"]','.lessons-page')
 page.go_back(wait_until='commit');settled(page,'.it-page')
 page.go_forward(wait_until='commit');settled(page,'.lessons-page')
 click(page,'.lesson-bar > a','.site-content--visible')
 assert page.locator('.intro-animation').count()==0
 assert page.evaluate('motionTest.token')==token
 # The resume is now same-tab; paper and nav animate only after transition.
 page.locator('.site-header__resume[href="/resume"]').click()
 page.locator('.resume-page').wait_for(timeout=20000)
 settled(page,'.resume-page')
 page.locator('.paper-sheet').first.wait_for(timeout=12000)
 page.wait_for_function("getComputedStyle(document.querySelector('.paper-roll')).display === 'none'",timeout=12000)
 assert page.evaluate('motionTest.token')==token
 click(page,'.resume-nav__btn--back','.site-content--visible')
 click(page,'.site-header__documents','.documents-page')
 click(page,'.documents-page__back','.site-content--visible')
 assert page.locator('.intro-animation').count()==0
 # Nested project preserves the homepage, scroll and canvas.
 page.locator('.skull-animation__canvas').wait_for(timeout=20000)
 page.evaluate("document.querySelector('.curtain-reveal').scrollIntoView()")
 page.locator('.curtain-reveal__stage[data-fabric="mesh"]').wait_for(state='attached',timeout=20000)
 page.locator('.project-card__details').first.scroll_into_view_if_needed()
 page.evaluate("window.testHome = document.querySelector('.site-content');window.testHomeY=scrollY")
 page.locator('.project-card__details').first.evaluate('el=>el.click()')
 settled(page,'.project-page')
 assert page.evaluate("window.testHome === document.querySelector('.site-content')")
 click(page,'.project-page__back','.site-content--visible')
 page.locator('.project-page').wait_for(state='detached')
 settled(page,'.site-content--visible')
 assert page.evaluate("window.testHome === document.querySelector('.site-content') && Math.abs(scrollY-window.testHomeY)<5"), page.evaluate('[scrollY,testHomeY]')
 data=page.evaluate('motionTest')
 assert not data['blank'] and data['token']==token and data['starts']==data['endings'],data
 assert len(data['resumeMasks'])<=1,data['resumeMasks']
 assert not errors,errors
 print('all internal routes, browser back/forward, résumé unroll, project scroll preserved',flush=True)
 ctx.close()

 ctx,page,errors=make_page(browser,{'width':390,'height':844},fallback=True)
 page.goto(base+'/it',wait_until='domcontentloaded');page.locator('#app-loader').wait_for(state='detached');settled(page,'.it-page')
 token=page.evaluate('motionTest.token')
 page.locator('.it-page footer a[href="/lessons"]').click()
 page.locator('.route-motion-veil').wait_for(state='attached')
 settled(page,'.lessons-page')
 assert page.evaluate('motionTest.token')==token
 assert not errors,errors
 print('phone, no snapshot API: smooth dark veil removed, no reload',flush=True)
 ctx.close()

 ctx,page,errors=make_page(browser,{'width':768,'height':1024},reduced=True)
 page.goto(base+'/it',wait_until='domcontentloaded');page.locator('#app-loader').wait_for(state='detached');settled(page,'.it-page')
 click(page,'.it-page footer a[href="/lessons"]','.lessons-page')
 assert page.evaluate('motionTest.starts')==0
 assert not errors,errors
 print('reduced motion: immediate navigation, no animation',flush=True)
 ctx.close()

 ctx,page,errors=make_page(browser,{'width':1024,'height':768})
 page.goto(base+'/it',wait_until='domcontentloaded');page.locator('#app-loader').wait_for(state='detached');settled(page,'.it-page')
 token=page.evaluate('motionTest.token')
 ctx.route('**/assets/LessonsPage-*.js',lambda r:r.abort())
 page.locator('.it-page footer a[href="/lessons"]').click()
 page.locator('.route-motion-error').wait_for(timeout=20000)
 assert page.locator('.it-page').is_visible() and page.locator('.lessons-page').count()==0
 assert not page.evaluate("document.documentElement.hasAttribute('data-route-motion')")
 page.go_back(wait_until='commit');page.locator('.route-motion-error').wait_for(state='detached');settled(page,'.it-page')
 assert page.evaluate('motionTest.token')==token and not errors,errors
 print('failed destination chunk: old page stays visible, browser back recovers',flush=True)
 ctx.close();browser.close()
