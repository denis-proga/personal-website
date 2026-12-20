"""Exercise the actual V2 request UI and older-server fallback. No real API writes."""
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright

base=os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1','localhost')
langs=['ru','uk','en','es','de']

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),
        args=['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
    posted=[]; errors=[]; version={'v':2}
    def make_page(width,height,lang,touch=False):
        ctx=browser.new_context(viewport={'width':width,'height':height},has_touch=touch,
            reduced_motion='reduce')
        ctx.add_init_script(f"localStorage.setItem('i18nextLng','{lang}')")
        ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
        def api(r):
            path=urlparse(r.request.url).path
            if r.request.method=='POST':
                posted.append((path,parse_qs(r.request.post_data or '',keep_blank_values=True)))
                r.fulfill(status=201,json={'reference':'12345678-0000-0000-0000-000000000000'})
            elif path=='/api/it/':
                data={'page':{'heading':'IT services','introduction':'Computer assistance','area':'Sabadell'},
                    'services':[{'id':1,'title':'Networking','audience':'both','skills':['Wi-Fi'],'examples':[]}],
                    'cases':[{'title':'Project','slug':'portfolio','description':''}],
                    'languages':langs if version['v']==2 else ['en'],
                    'slots':[(datetime.now(timezone.utc)+timedelta(days=3)).isoformat()],'reviews':[],'csrf':'fakecsrf'}
                if version['v']==2:data['requestVersion']=2
                r.fulfill(status=200,json=data)
            elif path=='/api/it/mine/':r.fulfill(status=200,json={'email':'','items':[]})
            else:r.fulfill(status=503,json={})
        ctx.route('**/api/**',api)
        page=ctx.new_page();page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(base+'/it',wait_until='domcontentloaded')
        page.wait_for_function("document.querySelector('.it-hero .it-primary') && !document.querySelector('.it-hero .it-primary').disabled")
        assert page.locator('.it-case').bounding_box()['height']<90
        page.locator('.it-hero .it-primary').click()
        dialog=page.locator('.it-page dialog[open]');dialog.wait_for()
        return ctx,page,dialog
    def fill_common(form):
        form.locator('select[name=service]').select_option('1')
        form.locator('textarea[name=details]').fill('Synthetic request')
        form.locator('input[name=name]').fill('Test')
        form.locator('input[name=email]').fill('test@example.invalid')
    def assert_no_overflow(dialog):
        assert dialog.evaluate('(el)=>el.scrollWidth<=el.clientWidth+1')
    # Real home consultation incl. building-dependent fields and hour/minute wheels.
    ctx,page,dialog=make_page(1440,900,'ru')
    form=dialog.locator('form').first
    fill_common(form)
    assert set(form.locator('select[name=language] option').evaluate_all('(options)=>options.map(o=>o.value)'))==set(langs)
    form.locator('select[name=language]').select_option('de')
    assert form.locator('input[name=city]').count()==0
    form.locator('input[name=consultation_mode][value=home]').check()
    for field,val in {'city':'Sabadell','province':'Barcelona','street':'Test street','street_number':'12B'}.items():
        form.locator('input[name='+field+']').fill(val)
    form.locator('select[name=address_kind]').select_option('house')
    assert form.locator('input[name=floor]').count()==0
    form.locator('select[name=address_kind]').select_option('apartment')
    form.locator('input[name=floor]').fill('2')
    form.locator('input[name=door]').fill('A')
    form.locator('.it-date-toggle').click()
    form.locator('.it-month-bar button').last.click()
    form.locator('.it-days button').nth(8).click()
    wheels=form.locator('.it-time-wheel')
    wheels.nth(0).focus();page.keyboard.press('Home');page.keyboard.press('ArrowUp')
    page.wait_for_function("document.querySelectorAll('.it-time-wheel')[0]?.getAttribute('aria-valuenow')==='1'")
    wheels.nth(1).focus();page.keyboard.press('Home');page.keyboard.press('ArrowUp');page.keyboard.press('ArrowUp')
    page.wait_for_function("document.querySelectorAll('.it-time-wheel')[1]?.getAttribute('aria-valuenow')==='2'")
    # Mouse wheel native scrolling (not a synthetic input value).
    wheels.nth(0).hover();page.mouse.wheel(0,114)
    page.wait_for_function("Number(document.querySelectorAll('.it-time-wheel')[0]?.getAttribute('aria-valuenow'))>1")
    page.wait_for_timeout(350)
    expected=form.locator('input[name=preferred]').input_value()
    assert expected.endswith(':02'),expected
    form.locator('.it-calendar-done').click()
    assert_no_overflow(dialog)
    # Help opens without losing draft, address, language, or preferred time.
    form.locator('.it-help-link').click()
    help_form=dialog.locator('form:visible')
    assert help_form.locator('input:not([type=hidden]),textarea').count()==4
    assert help_form.locator('textarea').input_value()=='Synthetic request'
    help_form.locator('.it-return-form').click()
    assert form.locator('input[name=door]').input_value()=='A'
    assert form.locator('input[name=preferred]').input_value()==expected
    form.locator('button.it-primary').click()
    dialog.locator('.it-ref').wait_for()
    path,fields=posted[-1]
    assert path=='/api/it/request-v2/'
    assert fields['mode']==['advice'] and fields['consultation_mode']==['home']
    assert fields['province']==['Barcelona'] and fields['door']==['A'] and fields['language']==['de']
    assert fields['preferred']==[expected]
    ctx.close()
    print('V2 consultation: five languages, adaptive address, calendar, mouse-wheel time, draft preserved, payload correct',flush=True)
    # Mobile, all languages. Common calendar/help present in every format.
    for width,lang in [(320,'de'),(390,'es'),(390,'uk'),(768,'en'),(390,'ru')]:
        ctx,page,dialog=make_page(width,720,lang,True)
        form=dialog.locator('form').first
        fill_common(form)
        for mode in ('visit','remote','project'):
            form.locator('select[name=mode]').select_option(mode)
            assert form.locator('input[name=consultation_mode]').count()==0
            assert form.locator('input[name=city]').count()==(1 if mode=='visit' else 0)
            assert form.locator('.it-date-toggle').is_visible() and form.locator('.it-help-link').is_visible()
        form.locator('select[name=mode]').select_option('advice')
        assert form.locator('input[name=consultation_mode][value=online]').is_checked()
        form.locator('.it-date-toggle').click()
        form.locator('.it-month-bar button').last.click()
        form.locator('.it-days button').first.click()
        assert_no_overflow(dialog)
        for wheel in form.locator('.it-time-wheel').all():
            assert wheel.evaluate('(el)=>el.scrollHeight>el.clientHeight')
        if lang=='es':
            # Real touch gesture scrolls a time wheel within the dialog.
            wheel=form.locator('.it-time-wheel').nth(1)
            wheel.scroll_into_view_if_needed()
            page.wait_for_timeout(150)
            rect=wheel.bounding_box()
            x=rect['x']+rect['width']/2; y=rect['y']+rect['height']/2
            start=int(wheel.get_attribute('aria-valuenow'))
            cdp=ctx.new_cdp_session(page)
            cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':x,'y':y+50}]})
            for step in (20,40,60,80,100):
                cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[{'x':x,'y':y+50-step}]})
                page.wait_for_timeout(20)
            cdp.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
            page.wait_for_function("(start)=>Number(document.querySelectorAll('.it-time-wheel')[1].getAttribute('aria-valuenow'))!==start",arg=start)
        form.locator('.it-calendar-done').click()
        form.locator('.it-help-link').click()
        help_form=dialog.locator('form:visible')
        assert help_form.locator('input:not([type=hidden]),textarea').count()==4
        help_form.locator('input[name=phone]').fill('123')
        help_form.locator('button.it-primary').click()
        assert help_form.locator('[aria-invalid=true]').count()==1
        help_form.locator('input[name=phone]').fill('+34 600 000 000')
        if lang=='ru':
            help_form.locator('button.it-primary').click()
            dialog.locator('.it-ref').wait_for()
            path,fields=posted[-1]
            assert path=='/api/it/request-v2/' and fields['mode']==['callback']
            assert fields['language']==['ru'] and fields['phone']==['+34 600 000 000']
            assert 'service' not in fields and 'city' not in fields
        assert_no_overflow(dialog)
        ctx.close()
        print('mobile/tablet format and callback',width,lang,flush=True)
    # During independent Render deployment, legacy forms remain usable
    # rather than silently posting unsupported new address/phone data.
    version['v']=1
    ctx,page,dialog=make_page(390,720,'en')
    form=dialog.locator('form').first
    fill_common(form)
    assert not form.locator('.it-date-toggle').count()
    assert form.locator('input[name=preferred]').count()==1
    form.locator('button.it-primary').click()
    dialog.locator('.it-ref').wait_for()
    assert posted[-1][0]=='/api/it/request/'
    assert len(posted)==3
    ctx.close();browser.close()
    assert not errors,errors
    print('PASS: V2 + old server fallback; only three synthetic successful submissions',flush=True)
