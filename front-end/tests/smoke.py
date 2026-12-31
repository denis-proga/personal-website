from playwright.sync_api import sync_playwright, expect
from urllib.parse import urlparse, parse_qs
import base64, os, time
from datetime import datetime, timezone
base=os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
# Never send test requests to production. All API responses are intercepted.
assert urlparse(base).hostname in ('127.0.0.1','localhost')
img=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jA1sAAAAASUVORK5CYII=')
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'), args=['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
    ctx=browser.new_context(viewport={'width':1440,'height':900})
    ctx.add_init_script("if (!localStorage.getItem('i18nextLng')) localStorage.setItem('i18nextLng','en')")
    ctx.route('**/*', lambda r: r.continue_() if r.request.url.startswith(base+'/') else r.abort())
    page=ctx.new_page()
    errors=[]
    page.on('pageerror', lambda e: errors.append(str(e)))
    mode={'failed':set(),'transient':{},'empty':set(),'calls':{},'posts':0,'accept_lesson':False,'forbidden':set()}
    def route(r):
        url=urlparse(r.request.url)
        path=url.path
        lang=parse_qs(url.query).get('lang',['en'])[0]
        if r.request.method!='GET':
            mode['posts']+=1
            if mode['accept_lesson'] and path=='/api/lessons/feedback/':
                mode['forbidden'].add('/api/lessons/session/')
                r.fulfill(status=200,json={'ok':True})
            else:
                r.fulfill(status=503,json={})
            return
        mode['calls'][path]=mode['calls'].get(path,0)+1
        if mode['transient'].get(path,0)>0:
            mode['transient'][path]-=1
            r.fulfill(status=503,json={});return
        if path in mode['forbidden']:
            r.fulfill(status=403,json={});return
        if path in mode['failed']:
            r.fulfill(status=503,json={});return
        if path.endswith('/file/'):
            r.fulfill(status=200,body=img,content_type='image/png',headers={'Cache-Control':'no-store'});return
        payloads={
          '/api/resume/':{'available':path not in mode['empty'],'language':lang,'name':'Test résumé '+lang,'role':'Developer','location':'Sabadell','hasPhoto':False,'sections':[{'id':1,'heading':'Skills','column':'left','layout':'tags','entries':[{'id':1,'title':'Django'}]}]},
          '/api/documents/':[] if path in mode['empty'] else [{'id':1,'title':'Test diploma '+lang,'type':'image/png'}],
          '/api/support/':{} if path in mode['empty'] else {'phone':'+34000000000','message':'Support message'},
          '/api/lessons/':{'directions':[] if path in mode['empty'] else [{'id':i,'source':source,'target':'en' if source=='es' else 'es','intro':'Lesson test','exercises':[{'kind':'choice','audience':'all','prompt':'Test question','choices':['A','B'],'answer':'A','explanation':'Correct'}]} for i,source in enumerate(('en','ru','uk','es','de'),1)],'slots':[],'reviews':[]},
          '/api/lessons/session/':{'csrf':'fakecsrf','email':'','bookings':[]},
          '/api/it/cabinet/':{'scope':'it','csrf':'fakecsrf','email':'','name':'','subscribed':False,'items':[],'now':datetime.now(timezone.utc).isoformat()},
          '/api/it/':{'services':[] if path in mode['empty'] else [{'id':1,'title':'IT service '+lang,'audience':'both','skills':['Networking'],'examples':[]}],'page':None,'cases':[],'slots':[],'reviews':[],'languages':['en'],'csrf':'fakecsrf'},
          '/api/it/mine/':{'email':'','items':[]},
        }
        if path in payloads:r.fulfill(status=200,json=payloads[path])
        else:r.fulfill(status=503,json={})
    page.route('**/api/**',route)
    def visit(path,lang='en'):
        if page.url.startswith(base):
            page.evaluate('(lang)=>localStorage.setItem("i18nextLng",lang)',lang)
        page.goto(base+path,wait_until='domcontentloaded')
    def check(txt, timeout=10000):
        page.get_by_text(txt,exact=True).first.wait_for(timeout=timeout)
    # First request gets temporary 503, recovery without refresh.
    for path,endpoint,txt in [('/resume','/api/resume/','Test résumé en'),('/documents','/api/documents/','Test diploma en')]:
        mode['transient'][endpoint]=2
        before=mode['calls'].get(endpoint,0)
        visit(path)
        check(txt,20000)
        assert mode['calls'][endpoint]-before >= 3
        print('auto recovery',path,flush=True)
    # 5 languages / desktop, tablet and phone sizes
    for i,lang in enumerate(['en','ru','uk','es','de']):
        page.set_viewport_size({'width':[1440,768,390,1440,390][i],'height':900})
        visit('/resume',lang);check('Test résumé '+lang)
        visit('/documents',lang);check('Test diploma '+lang)
        visit('/it',lang);check('IT service '+lang)
        visit('/lessons',lang);check('Lesson test')
        print('healthy routes',lang,flush=True)
    # IT design regression: all five native-language labels and current selection,
    # no clipped menu, retained contrast on hover, scrollable but scrollbar-free dialogs.
    for width,lang in [(1440,'en'),(768,'de'),(390,'ru'),(320,'es'),(390,'uk')]:
        page.set_viewport_size({'width':width,'height':650})
        visit('/it',lang);check('IT service '+lang)
        trigger=page.locator('.it-lang-trigger')
        menu=page.locator('.it-language-menu')
        trigger.click()
        assert trigger.get_attribute('aria-expanded')=='true'
        assert menu.locator('button').evaluate_all("(buttons)=>buttons.map(b=>b.querySelector('.it-lang-code').textContent)")==['RU','UA','EN','ES','DE']
        assert menu.locator('[aria-current=true]').get_attribute('lang')==lang
        assert menu.evaluate("(el)=>{const r=el.getBoundingClientRect();return r.left>=0 && r.right<=innerWidth}")
        if width>700:
            tb=trigger.bounding_box();mb=menu.bounding_box()
            assert abs(tb['x']+tb['width']/2-mb['x']-mb['width']/2)<1
        page.mouse.click(4,100)
        menu.wait_for(state='hidden')
        trigger.click();page.keyboard.press('Escape');menu.wait_for(state='hidden')
        assert trigger.evaluate('(el)=>document.activeElement===el')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert page.locator('.it-process .it-step').count()==3
        assert page.locator('.it-card .it-scope').inner_text().strip()
        page.wait_for_function("document.querySelector('.it-hero img')?.naturalWidth===1200 && document.querySelector('.it-hero img')?.naturalHeight===800")
        print('IT responsive language selector',width,lang,flush=True)
    # Choose another language without a page reload, and confirm the existing
    # translated API/catalogue and language persistence are unchanged.
    trigger.click()
    menu.locator('button[lang=en]').click()
    check('IT service en')
    assert trigger.inner_text().strip().startswith('EN')
    assert page.evaluate("localStorage.getItem('i18nextLng')")=='en'
    menu.wait_for(state='hidden')
    page.set_viewport_size({'width':1440,'height':900})
    page.wait_for_function("!document.querySelector('.it-hero .it-primary').disabled")
    primary=page.locator('.it-hero .it-primary')
    primary.hover()
    page.wait_for_function("getComputedStyle(document.querySelector('.it-hero .it-primary')).backgroundColor==='rgb(255, 194, 139)'")
    assert primary.evaluate("(el)=>getComputedStyle(el).color")=='rgb(39, 25, 11)'
    secondary=page.locator('.it-secondary')
    assert secondary.evaluate("(el)=>{const s=getComputedStyle(el);return s.backgroundColor==='rgba(0, 0, 0, 0)'&&s.borderTopWidth==='1px'}")
    secondary.hover()
    page.wait_for_function("getComputedStyle(document.querySelector('.it-secondary')).borderTopColor==='rgb(255, 175, 105)'")
    # Filter and expand cards remain usable.
    page.locator('.it-filters input').fill('nonexistent term')
    check('No matching services')
    page.locator('.it-filters input').fill('Networking')
    check('IT service en')
    page.locator('.it-card summary').click()
    assert page.locator('.it-card[open] li').inner_text()=='Networking'
    page.locator('.it-card summary').click()
    page.locator('.it-my-requests').click()
    page.locator('.cabinet-page .dc-auth input[type=email]').wait_for()
    assert '/it/account' in page.url
    page.locator('.cab-bar-actions a[href="/it"]').click()
    page.locator('.it-page .it-hero .it-primary').wait_for()
    dialog=page.locator('.it-page dialog[open]')
    page.set_viewport_size({'width':390,'height':620})
    primary.click()
    dialog.wait_for()
    assert dialog.evaluate("(el)=>el.scrollHeight>el.clientHeight")
    assert dialog.evaluate("(el)=>getComputedStyle(el).scrollbarWidth")=='none'
    dialog.evaluate("(el)=>el.scrollTop=el.scrollHeight")
    assert dialog.evaluate("(el)=>el.scrollTop>0")
    assert dialog.locator('button.it-primary').is_visible()
    page.keyboard.press('Escape')
    dialog.wait_for(state='detached')
    assert mode['posts']==0
    print('IT hover, catalogue, cabinet route, request modals and mobile overflow passed',flush=True)
    page.set_viewport_size({'width':1440,'height':900})
    if os.environ.get('PORTFOLIO_TEST_CDN') == '1':
        # Fresh browser catalogue: independent CDN remains readable when both API
        # and account endpoints fail. Live result must replace it without reload.
        snapshot = {
            'version': 1, 'publishedAt': int(time.time()*1000),
            'lessons': {'directions':[{'id':2,'source':'en','target':'es','intro':'CDN lesson','exercises':[]}], 'slots':[], 'csrf':'SECRET'},
            'it': {lang:{'page':None,'services':[{'id':2,'title':'CDN service '+lang,'audience':'both','skills':['Networking'],'examples':[]}], 'cases':[], 'slots':[], 'csrf':'SECRET'} for lang in ['en','ru','uk','es','de']}
        }
        page.route('**/portfolio-catalogues-v1.json',lambda r:r.fulfill(status=200,json=snapshot))
        for path, failed, cdn_text, live_text, action in [
            ('/it',{'/api/it/','/api/it/mine/'},'CDN service en','IT service en','Describe your task ↗'),
            ('/lessons',{'/api/lessons/','/api/lessons/session/'},'CDN lesson','Lesson test','Book a lesson'),
        ]:
            page.evaluate("Object.keys(localStorage).filter(k=>k.startsWith('deniscodes.catalog.v1.')).forEach(k=>localStorage.removeItem(k))")
            mode['failed']=failed
            visit(path)
            check(cdn_text)
            check('Showing a previously loaded catalogue. Booking and requests require a live connection.')
            if path=='/it':
                assert page.get_by_role('button',name=action).is_enabled()
            else:
                assert page.get_by_role('button',name=action).is_disabled()
            mode['failed']=set()
            check(live_text,20000)
            page.get_by_text(cdn_text,exact=True).first.wait_for(state='detached')
            assert 'SECRET' not in page.evaluate('JSON.stringify(localStorage)')
            print('first visit independent CDN -> live recovery',path,flush=True)
        mode['empty']={'/api/it/','/api/lessons/'}
        visit('/it');check('No matching services')
        # Every pair can be booked, so an empty catalogue only removes its texts.
        visit('/lessons');expect(page.get_by_role('button',name='Book a lesson')).to_be_enabled(timeout=12000)
        assert page.get_by_text('CDN lesson',exact=True).count()==0
        mode['empty']=set()
        page.unroute('**/portfolio-catalogues-v1.json')
        print('live unpublish overrides CDN',flush=True)
    mode['failed']={'/api/documents/1/file/'}
    visit('/documents');check('Test diploma en')
    page.get_by_text('Test diploma en',exact=True).click()
    page.get_by_role('button',name='Retry').wait_for(timeout=10000)
    mode['failed']=set()
    page.get_by_role('button',name='Retry').click()
    page.wait_for_function("document.querySelector('dialog img')?.naturalWidth > 0",timeout=10000)
    page.locator('dialog[open]').wait_for()
    page.keyboard.press('Escape')
    # Existing public cache, private request down; no mutation possible.
    visit('/it');check('IT service en')
    mode['failed']={'/api/it/','/api/it/mine/'}
    page.reload(wait_until='domcontentloaded')
    check('IT service en')
    assert page.get_by_role('button',name='Describe your task ↗').is_enabled()
    assert page.get_by_role('link',name='My account').is_enabled()
    page.get_by_role('button',name='Describe your task ↗').click()
    page.locator('dialog textarea').fill('Offline draft')
    page.keyboard.press('Escape')
    assert mode['posts']==0
    check('Showing a previously loaded catalogue. Booking and requests require a live connection.')
    mode['failed']=set()
    page.get_by_role('link',name='My account').wait_for()
    page.get_by_text('Showing a previously loaded catalogue. Booking and requests require a live connection.',exact=True).wait_for(state='detached',timeout=20000)
    print('IT cached catalogue, interactive draft -> recovery',flush=True)
    # Opened directly, not from the IT page: same width everywhere, own motion.
    size=page.viewport_size
    for width in (1280,1920,2560,3840):
        page.set_viewport_size({'width':width,'height':1000})
        visit('/lessons');check('Lesson test')
        edges=page.locator('.lesson-bar,.lesson-hero,.dc-public-reviews,.lessons-page footer').evaluate_all(
            '(items)=>items.map(e=>{const r=e.getBoundingClientRect();return [Math.round(r.left),Math.round(r.right)]})')
        assert len(edges)>=3 and all(edge==edges[0] for edge in edges),(width,edges)
        assert edges[0][1]-edges[0][0]<=1450,(width,edges)
    assert page.locator('.it-lang-caret').evaluate('e=>getComputedStyle(e).transitionDuration')=='0.2s'
    page.set_viewport_size(size)
    visit('/lessons');check('Lesson test')
    mode['failed']={'/api/lessons/session/'}
    page.reload(wait_until='domcontentloaded')
    check('Lesson test')
    assert page.get_by_role('button',name='Book a lesson').is_disabled()
    mode['failed']=set()
    expect(page.get_by_role('button',name='Book a lesson')).to_be_enabled(timeout=12000)
    print('lessons partial outage -> recovery',flush=True)
    # Explicit unpublish supersedes previously cached inventory
    mode['empty']={'/api/lessons/','/api/it/','/api/resume/','/api/documents/'}
    visit('/lessons');expect(page.get_by_role('button',name='Book a lesson')).to_be_enabled(timeout=12000)
    assert page.get_by_text('Lesson test',exact=True).count()==0
    visit('/it');check('No matching services')
    visit('/resume');check('The résumé is currently unavailable.')
    visit('/documents');check('No documents published yet.')
    mode['empty']=set()
    print('explicit hide / empty honored',flush=True)
    # homepage baseline, original canvases.
    visit('/?skipIntro=1')
    page.locator('.skull-animation__canvas').wait_for(timeout=30000)
    # Header menu and the guide: center on desktop, dismiss only on outside
    # clicks, retain all five options and the responsive mobile row.
    language_toggle=page.locator('.site-header__lang-toggle')
    language_menu=page.locator('.site-header__lang-menu')
    guide_toggle=page.locator('.site-guide__toggle')
    guide_items=page.locator('.site-guide__item')
    language_toggle.click()
    assert language_menu.locator('button').all_text_contents()==['RU','UA','EN','ES','DE']
    button_box=language_toggle.bounding_box(); menu_box=language_menu.bounding_box()
    assert abs(button_box['x']+button_box['width']/2-menu_box['x']-menu_box['width']/2)<1
    page.locator('.site-header__identity').click()
    language_menu.wait_for(state='detached')
    guide_toggle.click()
    assert guide_items.count()==8
    assert guide_items.first.locator('a').count()==0
    assert guide_items.first.locator('span').last.inner_text()=='Book language lessons or request IT support'
    assert page.locator('.about-service-links a').evaluate_all('(links) => links.map(link => link.getAttribute("href"))')==['/it','/lessons']
    guide_toggle.click()
    # The guide is a separate animated control. Finish its collapse and
    # establish the mobile test's first-floor starting position explicitly;
    # Playwright can scroll the document when clicking a moving element.
    page.wait_for_function("document.querySelector('.site-guide__panel').getBoundingClientRect().height < 1")
    page.set_viewport_size({'width':390,'height':844})
    page.evaluate('window.scrollTo(0,0)')
    page.wait_for_function("scrollY <= 1 && !document.querySelector('.site-header--hidden') && Math.abs(document.querySelector('.site-header').getBoundingClientRect().top) < 1")
    burger=page.locator('.site-header__burger')
    burger.click()
    page.wait_for_function("getComputedStyle(document.querySelector('.site-header__actions')).opacity === '1' && getComputedStyle(document.querySelector('.site-header__actions')).transform === 'matrix(1, 0, 0, 1, 0, 0)'")
    language_toggle.click()
    assert language_menu.locator('button').all_text_contents()==['RU','UA','EN','ES','DE']
    assert language_menu.evaluate('(el) => getComputedStyle(el).position')=='static'
    assert language_menu.evaluate('(el) => el.getBoundingClientRect().right <= innerWidth')
    # Reproduce a short browser scroll correction, with both menus open.
    # The previous code discarded them as soon as the header began exiting.
    assert page.evaluate("""() => new Promise(resolve => {
      const header=document.querySelector('.site-header');
      const about=document.getElementById('about');
      const finish=seen=>{watch.disconnect();clearTimeout(timeout);window.scrollTo(0,0);resolve(seen)};
      const watch=new MutationObserver(()=>{
        if(header.classList.contains('site-header--hidden')) finish(true);
      });
      watch.observe(header,{attributes:true,attributeFilter:['class']});
      const timeout=setTimeout(()=>finish(false),5000);
      window.scrollTo(0,Math.ceil(about.getBoundingClientRect().bottom+scrollY-innerHeight*.9+25));
    })"""), 'Transient scroll did not exercise the header exit'
    page.wait_for_function("scrollY <= 1 && !document.querySelector('.site-header--hidden') && Math.abs(document.querySelector('.site-header').getBoundingClientRect().top) < 1")
    assert burger.get_attribute('aria-expanded')=='true', 'Transient scroll closed the mobile menu'
    assert language_menu.locator('button').all_text_contents()==['RU','UA','EN','ES','DE']
    page.locator('.site-header__identity').click()
    language_menu.wait_for(state='detached')
    assert burger.get_attribute('aria-expanded')=='true', page.evaluate("({scrollY,aboutBottom:document.getElementById('about').getBoundingClientRect().bottom,header:document.querySelector('.site-header').className,focused:document.activeElement?.className})")
    # A transient GSAP pin measurement must not hide the header or close
    # its menu while the visitor is still at the top of the first floor.
    page.evaluate('window.scrollTo(0,0)')
    page.wait_for_function('window.scrollY <= 1')
    page.evaluate("""() => {
      const stack=document.getElementById('stack');
      const measure=stack.getBoundingClientRect.bind(stack);
      stack.getBoundingClientRect=()=>{const r=measure();return new DOMRect(r.x,0,r.width,r.height)};
      window.dispatchEvent(new Event('scroll'));
    }""")
    try:
        page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        page.wait_for_timeout(150)
        assert burger.get_attribute('aria-expanded')=='true', 'Pin refresh closed the menu on the first floor'
        assert page.locator('.site-header--hidden').count()==0
    finally:
        page.evaluate("delete document.getElementById('stack').getBoundingClientRect; window.dispatchEvent(new Event('scroll'))")
    # A sustained departure still closes the mobile menu. Returning to the
    # top leaves it closed and it can be opened normally again.
    page.evaluate("window.scrollTo(0,document.getElementById('about').getBoundingClientRect().bottom+scrollY+10)")
    page.wait_for_function("document.querySelector('.site-header--hidden') && document.querySelector('.site-header__burger').getAttribute('aria-expanded') === 'false'")
    page.evaluate('window.scrollTo(0,0)')
    page.wait_for_function("scrollY <= 1 && !document.querySelector('.site-header--hidden') && Math.abs(document.querySelector('.site-header').getBoundingClientRect().top) < 1")
    burger.click()
    assert burger.get_attribute('aria-expanded')=='true'
    burger.click()
    page.set_viewport_size({'width':1440,'height':900})
    page.evaluate('window.scrollTo(0,0)')
    print('language dropdown and guide regression passed',flush=True)
    page.locator('.support-trigger').wait_for()
    page.locator('.support-trigger').click()
    check('Support message')
    page.keyboard.press('Escape')
    page.wait_for_timeout(3000)
    print('canvases',page.locator('.skull-animation__canvas').count(),page.locator('.curtain-fabric').count(),flush=True)
    print('gl',page.evaluate("!!document.createElement('canvas').getContext('webgl2')"),flush=True)
    # Original canvas (not a CSS curtain) should render when floor 3 enters.
    page.evaluate("document.querySelector('.curtain-reveal').scrollIntoView()")
    page.locator('.curtain-reveal__stage[data-fabric="mesh"]').wait_for(state='attached',timeout=20000)
    print('original curtain renderer active',flush=True)
    # The request is never replayed, and typed fields survive a failed POST.
    visit('/it');check('IT service en')
    page.get_by_role('button',name='Describe your task ↗').click()
    page.locator('select[name=service]').select_option('1')
    page.locator('textarea[name=details]').fill('Synthetic test; no real inquiry.')
    page.locator('input[name=name]').fill('Test')
    page.locator('input[name=email]').fill('test@example.invalid')
    page.get_by_role('button',name='Send request →').click()
    check('Email is temporarily unavailable.')
    assert mode['posts']==1
    assert page.locator('textarea[name=details]').input_value()=='Synthetic test; no real inquiry.'
    page.wait_for_timeout(3500)
    assert mode['posts']==1
    print('failed POST is not replayed; input retained',flush=True)
    # A successful write followed by a failed session refresh must not
    # crash the UI or make the visitor repeat the write.
    mode['accept_lesson']=True
    visit('/lessons');check('Lesson test')
    expect(page.get_by_role('button',name='Book a lesson')).to_be_enabled(timeout=12000)
    page.get_by_role('button',name='Ask a question ↗').click()
    page.locator('dialog input[name=email]').fill('test@example.invalid')
    page.locator('dialog textarea[name=text]').fill('Synthetic feedback')
    page.locator('dialog button[type=submit], dialog form button').last.click()
    check('The server accepted the action, but the updated information could not be loaded. Reconnect before sending anything again.')
    assert mode['posts']==2
    assert page.get_by_role('link',name='My account').is_enabled()
    assert page.get_by_role('button',name='Ask a question ↗').is_disabled()
    mode['forbidden']=set()
    mode['accept_lesson']=False
    page.get_by_role('button',name='Retry').click()
    expect(page.get_by_role('button',name='Book a lesson')).to_be_enabled(timeout=12000)
    print('acknowledged POST + failed follow-up read handled safely',flush=True)
    # heart not silently disappearing after failure.
    visit('/?skipIntro=1')
    mode['failed']={'/api/support/'}
    page.reload(wait_until='domcontentloaded')
    page.locator('.support-trigger').wait_for(timeout=20000)
    page.locator('.support-trigger').click()
    check('Connecting to the server… The page will continue when it responds.')
    mode['failed']=set()
    check('Support message',12000)
    page.keyboard.press('Escape')
    mode['empty']={'/api/support/'}
    page.reload(wait_until='domcontentloaded')
    page.locator('.skull-animation__canvas').wait_for(timeout=30000)
    page.locator('.support-trigger').wait_for(state='detached',timeout=12000)
    assert mode['posts']==2, mode['posts']
    print('support outage -> recovery, explicit disabled respected',flush=True)
    assert not errors,errors
    print('PASS: no uncaught browser errors; only the two intentional mocked POSTs',flush=True)
    browser.close()
