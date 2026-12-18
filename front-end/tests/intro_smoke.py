"""Browser regression of the loader → intro handoff and graphics fallback.
All traffic stays on the local Vite preview, with synthetic API responses.
"""
import os
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

base = os.environ.get('PORTFOLIO_TEST_URL', 'http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1', 'localhost')

# Observe actual DOM phase changes and transforms, including a deliberate
# 320-ms interruption during flight. No instrumentation is shipped to users.
observer = """() => {
  const events = window.introTest = { phases: [], rotations: [], sizes: [], invalid: [], times: {} };
  let last;
  const observe = () => {
    const loader = document.querySelector('#app-loader');
    const intro = document.querySelector('.intro-animation');
    const phase = intro?.dataset.phase || '';
    if (phase && phase !== last) {
      events.phases.push(phase);
      events.times[phase] = performance.now();
      if (phase === 'revealing' && loader && !loader.classList.contains('is-done')) {
        // The helper adds the fade class in the same synchronous task.
        events.invalid.push('fade not started');
      }
      if (phase === 'finishing' && intro.querySelector('.intro-animation__blackout').style.opacity === '1') {
        events.fullBlack = true;
      }
      if (phase === 'playing') {
        if (loader) events.invalid.push('loader still present during flight');
        if (document.querySelector('.site-content--visible')) events.invalid.push('home started too early');
        if (window.__testIntroStall) setTimeout(() => {
          if (document.querySelector('.intro-animation[data-phase="playing"]')) {
            const end = performance.now()+320;
            while (performance.now() < end) {}
            events.stall = true;
          }
        }, 1050);
      }
    }
    last = phase;
    if (loader) {
      const ring = loader.querySelector('.app-loader__ring');
      if (ring) {
        const transform = getComputedStyle(ring).transform;
        if (events.rotations.length < 400 && transform !== events.rotations.at(-1)) {
          events.rotations.push(transform);
        }
      }
    }
    if (phase === 'playing') {
      const canvas = intro.querySelector('canvas');
      const size = canvas.width + 'x' + canvas.height;
      if (!events.sizes.includes(size)) events.sizes.push(size);
    }
    if (phase === 'finishing' && intro.classList.contains('intro-animation--hidden')) {
      events.finishedNormally = true;
      if (intro.querySelector('.intro-animation__skip')) events.invalid.push('Skip visible after finish');
      if (document.querySelector('.skull-animation__canvas')) events.invalid.push('skull activated during reveal');
      if (document.querySelector('.site-content--intro-reveal')) events.homeBehind = true;
    }
    if (document.querySelector('.site-content--visible') && !events.times.home)
      events.times.home = performance.now();
  };
  new MutationObserver(observe).observe(document, {
    attributes:true, attributeFilter:['data-phase','class'], subtree:true, childList:true
  });
  const sample = () => { observe(); requestAnimationFrame(sample); };
  requestAnimationFrame(sample);
}"""

def new_page(browser, viewport, *, no_gl=False, stall=False, slow=False):
    context = browser.new_context(viewport=viewport)
    context.add_init_script("localStorage.setItem('i18nextLng','en')")
    context.add_init_script(f"window.__testIntroStall = {str(stall).lower()}")
    if slow:
        # Emulate an exceptionally slow presentation cadence, not a specific GPU.
        context.add_init_script("""(() => {
          window.requestAnimationFrame = callback => setTimeout(() => callback(performance.now()),80);
          window.cancelAnimationFrame = id => clearTimeout(id);
        })()""")
    context.add_init_script(f"({observer})()")
    if no_gl:
        context.add_init_script("""(() => {
          const original = HTMLCanvasElement.prototype.getContext;
          HTMLCanvasElement.prototype.getContext = function(kind,...args) {
            if (['webgl','webgl2','experimental-webgl'].includes(kind)) return null;
            return original.call(this,kind,...args);
          };
        })()""")
    context.route('**/*', lambda r: r.continue_() if r.request.url.startswith(base+'/') else r.abort())
    context.route('**/api/**', lambda r:r.fulfill(status=503,json={}))
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    return context, page, errors

def check_home(page):
    page.locator('#app-loader').wait_for(state='detached', timeout=25000)
    page.locator('.intro-animation').wait_for(state='detached', timeout=20000)
    page.locator('.site-content--visible').wait_for(timeout=20000)
    page.wait_for_function("document.body.style.overflow !== 'hidden'")

with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),
        args=['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']
    )
    context,page,errors=new_page(browser,{'width':1440,'height':900},stall=True)
    page.goto(base+'/',wait_until='domcontentloaded')
    page.locator('.intro-animation[data-phase="playing"]').wait_for(timeout=20000)
    assert page.locator('#app-loader').count()==0
    assert page.locator('.site-content--visible').count()==0
    check_home(page)
    data=page.evaluate('window.introTest')
    assert data['phases']==['preparing','revealing','playing','finishing'],data['phases']
    assert len(set(data['rotations']))>=3,data['rotations']
    assert len(data['sizes'])==1,data['sizes']
    assert not data['invalid'],data['invalid']
    assert data.get('stall'),data
    assert data.get('finishedNormally'),data
    assert data.get('fullBlack') and data.get('homeBehind'),data
    assert data['times']['finishing']-data['times']['playing']>=1900
    assert abs(data['times']['home']-data['times']['finishing'])<250,data
    timings=page.evaluate("""() => ({
      paint: performance.getEntriesByName('first-contentful-paint')[0]?.startTime,
      app: performance.getEntriesByName('portfolio:app-start')[0]?.startTime
    })""")
    assert timings['paint'] is not None and timings['app'] >= timings['paint'],timings
    assert not errors,errors
    print('desktop: loader painted before app start, stable quality, 320 ms stall recovery and immediate reveal; flight %.0f ms' % (data['times']['finishing']-data['times']['playing']),flush=True)
    context.close()

    context,page,errors=new_page(browser,{'width':390,'height':844})
    page.goto(base+'/',wait_until='domcontentloaded')
    page.locator('.intro-animation[data-phase="playing"]').wait_for(timeout=20000)
    check_home(page)
    data=page.evaluate('window.introTest')
    assert data.get('fullBlack') and data.get('finishedNormally') and data.get('homeBehind'),data
    assert not data['invalid'],data['invalid']
    assert abs(data['times']['home']-data['times']['finishing'])<250,data
    assert len(data['sizes'])==1,data
    assert not errors,errors
    print('phone: natural finish, no black hold or visible Skip, animation starts after reveal',flush=True)
    page.reload(wait_until='domcontentloaded')
    page.locator('.intro-animation[data-phase="playing"]').wait_for(timeout=20000)
    page.get_by_role('button',name='Skip',exact=True).click()
    check_home(page)
    assert not errors,errors
    print('phone: Skip still works',flush=True)
    context.close()

    context,page,errors=new_page(browser,{'width':768,'height':1024},no_gl=True)
    page.goto(base+'/',wait_until='domcontentloaded')
    check_home(page)
    assert not errors,errors
    print('tablet: unavailable WebGL safely opens home',flush=True)
    # Direct pages and the original explicit skip path must not wait for intro.
    for path in ['/?skipIntro=1','/resume','/documents','/lessons','/it']:
        page.goto(base+path,wait_until='domcontentloaded')
        page.locator('#app-loader').wait_for(state='detached',timeout=20000)
        assert page.locator('.intro-animation').count()==0
    assert not errors,errors
    print('direct routes: loader removed, no unwanted intro',flush=True)
    context.close()
    context,page,errors=new_page(browser,{'width':390,'height':844},slow=True)
    page.goto(base+'/',wait_until='domcontentloaded')
    check_home(page)
    data=page.evaluate('window.introTest')
    assert 'playing' not in data['phases'],data['phases']
    assert not errors,errors
    print('very low frame rate: safely skips unplayable 3D flight, no stuck loader',flush=True)
    context.close()

    context,page,errors=new_page(browser,{'width':1280,'height':720})
    context.route('**/assets/main-*.js',lambda r:r.abort())
    page.goto(base+'/',wait_until='domcontentloaded')
    page.locator('#boot-retry').wait_for(state='visible',timeout=20000)
    assert 'Could not load the portfolio' in page.locator('#boot-status').inner_text()
    context.unroute('**/assets/main-*.js')
    page.locator('#boot-retry').click()
    check_home(page)
    assert not errors,errors
    print('failed app import: clear Retry control, successful recovery',flush=True)
    context.close()
    browser.close()
