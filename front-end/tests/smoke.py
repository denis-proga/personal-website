from playwright.sync_api import sync_playwright
from urllib.parse import urlparse, parse_qs
import base64, os, time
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
          '/api/lessons/':{'directions':[] if path in mode['empty'] else [{'id':1,'source':'en','target':'es','intro':'Lesson test','exercises':[{'kind':'choice','audience':'all','prompt':'Test question','choices':['A','B'],'answer':'A','explanation':'Correct'}]}],'slots':[],'reviews':[]},
          '/api/lessons/session/':{'csrf':'fakecsrf','email':'','bookings':[]},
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
            ('/lessons',{'/api/lessons/','/api/lessons/session/'},'CDN lesson','Lesson test','Choose a time'),
        ]:
            page.evaluate("Object.keys(localStorage).filter(k=>k.startsWith('deniscodes.catalog.v1.')).forEach(k=>localStorage.removeItem(k))")
            mode['failed']=failed
            visit(path)
            check(cdn_text)
            check('Showing a previously loaded catalogue. Booking and requests require a live connection.')
            assert page.get_by_role('button',name=action).is_disabled()
            mode['failed']=set()
            check(live_text,20000)
            page.get_by_text(cdn_text,exact=True).first.wait_for(state='detached')
            assert 'SECRET' not in page.evaluate('JSON.stringify(localStorage)')
            print('first visit independent CDN -> live recovery',path,flush=True)
        mode['empty']={'/api/it/','/api/lessons/'}
        visit('/it');check('No matching services')
        visit('/lessons');check('No options available yet')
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
    assert page.get_by_role('button',name='Describe your task ↗').is_disabled()
    assert page.get_by_role('button',name='My requests').is_disabled()
    check('Showing a previously loaded catalogue. Booking and requests require a live connection.')
    mode['failed']=set()
    page.get_by_role('button',name='My requests').wait_for()
    page.wait_for_function("!document.querySelector('.it-bar nav button').disabled",timeout=12000)
    print('IT cached read only -> recovery',flush=True)
    visit('/lessons');check('Lesson test')
    mode['failed']={'/api/lessons/session/'}
    page.reload(wait_until='domcontentloaded')
    check('Lesson test')
    assert page.get_by_role('button',name='Choose a time').is_disabled()
    mode['failed']=set()
    page.wait_for_function("!document.querySelector('.lesson-bar nav button').disabled",timeout=12000)
    print('lessons partial outage -> recovery',flush=True)
    # Explicit unpublish supersedes previously cached inventory
    mode['empty']={'/api/lessons/','/api/it/','/api/resume/','/api/documents/'}
    visit('/lessons');check('No options available yet')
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
    page.set_viewport_size({'width':390,'height':844})
    burger=page.locator('.site-header__burger')
    burger.click(); language_toggle.click()
    assert language_menu.locator('button').all_text_contents()==['RU','UA','EN','ES','DE']
    assert language_menu.evaluate('(el) => getComputedStyle(el).position')=='static'
    assert language_menu.evaluate('(el) => el.getBoundingClientRect().right <= innerWidth')
    page.locator('.site-header__identity').click()
    language_menu.wait_for(state='detached')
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
    page.wait_for_function("!document.querySelector('.lesson-bar nav button').disabled")
    page.get_by_role('button',name='Ask a question ↗').click()
    page.locator('dialog input[name=email]').fill('test@example.invalid')
    page.locator('dialog textarea[name=text]').fill('Synthetic feedback')
    page.locator('dialog button[type=submit], dialog form button').last.click()
    check('The server accepted the action, but the updated information could not be loaded. Reconnect before sending anything again.')
    assert mode['posts']==2
    assert page.get_by_role('button',name='My lessons').is_disabled()
    mode['forbidden']=set()
    mode['accept_lesson']=False
    page.get_by_role('button',name='Retry').click()
    page.wait_for_function("!document.querySelector('.lesson-bar nav button').disabled")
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
