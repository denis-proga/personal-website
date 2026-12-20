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
    posted=[]; errors=[]; version={'v':2}; forced_error={}; asleep={'value':False}; availability_calls=[]
    def make_page(width,height,lang,touch=False,cold=False):
        ctx=browser.new_context(viewport={'width':width,'height':height},has_touch=touch,
            reduced_motion='reduce')
        ctx.add_init_script(f"localStorage.setItem('i18nextLng','{lang}')")
        ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
        def api(r):
            path=urlparse(r.request.url).path
            if r.request.method=='POST':
                posted.append((path,parse_qs(r.request.post_data or '',keep_blank_values=True)))
                if forced_error:
                    r.fulfill(status=forced_error['status'],json=forced_error.get('body',{}));forced_error.clear();return
                r.fulfill(status=201,json={'reference':'12345678-0000-0000-0000-000000000000'})
            elif asleep['value']:
                r.fulfill(status=503,json={})
            elif path=='/api/it/availability/':
                month=parse_qs(urlparse(r.request.url).query)['month'][0]
                day=(datetime.now(timezone.utc)+timedelta(days=2)).date().isoformat()
                availability_calls.append(path)
                r.fulfill(status=200,json={'days':{day:['07:00','09:15','09:30']} if day.startswith(month) else {},'duration':120,'today':datetime.now(timezone.utc).date().isoformat()})
            elif path=='/api/it/':
                data={'page':{'heading':'IT services','introduction':'Computer assistance','area':'Sabadell'},
                    'services':[{'id':1,'title':'Networking','audience':'both','skills':['Wi-Fi'],'examples':[]}],
                    'cases':[{'title':'Project','slug':'portfolio','description':''}],
                    'languages':langs if version['v']>=2 else ['en'],
                    'slots':[(datetime.now(timezone.utc)+timedelta(days=3)).isoformat()],'reviews':[],'csrf':'fakecsrf'}
                if version['v']>=2:data['requestVersion']=2
                if version['v']>=3:data['requestFormVersion']=3
                if version['v']==4:data['bookingVersion']=1
                r.fulfill(status=200,json=data)
            elif path=='/api/it/mine/':r.fulfill(status=200,json={'email':'','items':[]})
            else:r.fulfill(status=503,json={})
        ctx.route('**/api/**',api)
        page=ctx.new_page();page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(base+'/it',wait_until='domcontentloaded')
        page.wait_for_function("document.querySelector('.it-hero .it-primary') && !document.querySelector('.it-hero .it-primary').disabled")
        if not cold:
            page.locator('.it-case').wait_for()
            page.wait_for_function("!document.querySelector('.it-section > p[role=status]')")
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
    ctx.close()
    print('PASS: V2 and old server fallback; three synthetic successful submissions',flush=True)
    version['v']=3
    for width,lang in [(1440,'ru'),(320,'de'),(390,'es'),(768,'en'),(390,'uk')]:
        ctx,page,dialog=make_page(width,800,lang,width<800)
        form=dialog.locator('form').first
        assert form.locator('select[name=language]').count()==0
        assert form.locator('input[name=language]').input_value()==lang
        assert form.locator('textarea').evaluate("el=>getComputedStyle(el).resize")=='vertical'
        assert_no_overflow(dialog)
        before=len(posted)
        form.locator('button.it-primary').click()
        assert form.locator('select[name=service]').get_attribute('aria-invalid')=='true'
        assert form.locator('.it-date-toggle').get_attribute('aria-invalid')=='true'
        assert len(posted)==before
        fill_common(form)
        form.locator('input[name=email]').fill('invalid')
        for mode in ('remote','project','advice','visit'):
            form.locator('select[name=mode]').select_option(mode)
            form.locator('button.it-primary').click()
            assert form.locator('.it-date-toggle').get_attribute('aria-invalid')=='true'
            assert form.locator('input[name=email]').get_attribute('aria-invalid')=='true'
            assert len(posted)==before
        assert form.locator('input[name=city]').count()==1
        assert form.locator('input[name=street]').count()==1
        assert form.locator('input[name=province]').get_attribute('aria-invalid')=='true'
        fill_common(form)
        for field,val in {'city':'Sabadell','province':'Barcelona','street':'Synthetic street','street_number':'12B'}.items():
            form.locator('input[name='+field+']').fill(val)
        form.locator('select[name=address_kind]').select_option('apartment')
        form.locator('input[name=floor]').fill('2')
        form.locator('input[name=door]').fill('A')
        form.locator('select[name=address_kind]').select_option('house')
        assert form.locator('input[name=floor]').count()==0
        form.locator('select[name=address_kind]').select_option('apartment')
        assert form.locator('input[name=door]').input_value()=='A'
        form.locator('textarea').fill('Long content '+('word '*450))
        assert_no_overflow(dialog)
        if width==1440:
            form.locator('textarea').scroll_into_view_if_needed()
            rect=form.locator('textarea').bounding_box()
            page.mouse.move(rect['x']+rect['width']-3,rect['y']+rect['height']-3)
            page.mouse.down();page.mouse.move(rect['x']+rect['width']+180,rect['y']+rect['height']+55,steps=8);page.mouse.up()
            after=form.locator('textarea').bounding_box()
            assert after['width']<=rect['width']+1 and after['height']>rect['height']
            assert_no_overflow(dialog)
        form.locator('.it-date-toggle').click()
        form.locator('.it-calendar-done').click()
        assert form.locator('.it-calendar-panel').is_visible()
        assert form.locator('.it-date-toggle').get_attribute('aria-invalid')=='true'
        form.locator('.it-month-bar button').last.click()
        form.locator('.it-days button').first.click()
        form.locator('.it-calendar-done').click()
        assert not form.locator('.it-calendar-panel').count()
        selected=form.locator('input[name=preferred]').input_value()
        assert selected
        assert_no_overflow(dialog)
        form.locator('.it-help-link').click()
        callback=dialog.locator('form:visible')
        assert callback.locator('input:not([type=hidden]),textarea').count()==4
        callback.locator('.it-phone-prefix').click()
        callback.locator('.it-phone-menu input').fill('380')
        callback.locator('.it-phone-options button').click()
        callback.locator('input[name=phone_local]').fill('671234567')
        assert callback.locator('input[name=phone_local]').input_value()=='67 123 45 67'
        callback.locator('input[name=phone_local]').fill('123')
        callback.locator('button.it-primary').click()
        assert callback.locator('input[name=phone_local]').get_attribute('aria-invalid')=='true'
        assert len(posted)==before
        callback.locator('input[name=phone_local]').fill('+34 531 433 115')
        assert callback.locator('.it-phone-prefix').inner_text().startswith('+34')
        assert callback.locator('input[name=phone_local]').input_value()=='531 433 115'
        assert_no_overflow(dialog)
        if lang=='es':
            forced_error.update(status=400,body={'errors':{'phone':'phone'}})
            callback.locator('button.it-primary').click()
            callback.locator('[aria-invalid=true]').wait_for()
            assert callback.locator('input[name=phone_local]').get_attribute('aria-invalid')=='true'
            callback.locator('input[name=phone_local]').fill('600000000')
            callback.locator('button.it-primary').click()
            dialog.locator('.it-ref').wait_for()
            path,fields=posted[-1]
            assert path=='/api/it/request-v3/' and fields['phone']==['+34 600 000 000']
            assert fields['language']==['es'] and 'preferred' not in fields and 'city' not in fields
        else:
            callback.locator('.it-return-form').click()
            assert form.locator('input[name=preferred]').input_value()==selected
            assert form.locator('input[name=door]').input_value()=='A'
            form.locator('button.it-primary').click()
            dialog.locator('.it-ref').wait_for()
            path,fields=posted[-1]
            assert path=='/api/it/request-v3/' and fields['mode']==['visit']
            assert fields['language']==[lang] and fields['preferred']==[selected] and fields['door']==['A']
        ctx.close();print('V3 form validation, international phone, date, address, layout',width,lang,flush=True)
    version['v']=4
    ctx,page,dialog=make_page(390,800,'en',True)
    form=dialog.locator('form').first
    fill_common(form)
    form.locator('select[name=mode]').select_option('project')
    form.locator('input[name=consultation_mode][value=home]').check()
    for field,val in {'city':'Sabadell','province':'Barcelona','street':'Synthetic street','street_number':'12B'}.items():
        form.locator('input[name='+field+']').fill(val)
    form.locator('select[name=address_kind]').select_option('house')
    form.locator('.it-date-toggle').click()
    day=(datetime.now(timezone.utc)+timedelta(days=2)).date()
    if day.month!=datetime.now(timezone.utc).date().month:
        form.locator('.it-month-bar button').last.click()
    form.locator('.it-days button:enabled').first.click()
    assert form.locator('input[name=preferred]').input_value().endswith('07:00')
    assert form.locator('.it-reservation-note').inner_text().find('2 hours')>=0
    wheels=form.locator('.it-time-wheel')
    assert wheels.nth(0).locator('div').all_text_contents()==['07','09']
    wheels.nth(0).focus();page.keyboard.press('End')
    page.wait_for_function("document.querySelector('input[name=preferred]').value.endsWith('09:15')")
    assert wheels.nth(1).locator('div').all_text_contents()==['15','30']
    form.locator('.it-calendar-done').click()
    before=len(posted)
    forced_error.update(status=409,body={'errors':{'preferred':'timeUnavailable'}})
    form.locator('button.it-primary').click()
    form.locator('.it-calendar-panel').wait_for()
    form.locator('.it-input-error').wait_for()
    assert form.locator('textarea').input_value()=='Synthetic request'
    form.locator('.it-days button:enabled').first.click()
    form.locator('.it-calendar-done').click()
    form.locator('button.it-primary').click()
    dialog.locator('.it-ref').wait_for()
    assert len(posted)==before+2 and posted[-1][0]=='/api/it/request-v4/'
    assert posted[-1][1]['consultation_mode']==['home']
    assert posted[-1][1]['request_key']
    assert posted[-1][1]['preferred'][0].endswith('07:00')
    ctx.close()
    print('V4 live availability, filtered wheels, conflict recovery, project address, reservation',flush=True)
    # First visit, both backend reads fail while the user fills the simpler form.
    asleep['value']=True
    ctx,page,dialog=make_page(390,800,'en',True,cold=True)
    form=dialog.locator('form').first
    form.locator('textarea').fill('Cold draft')
    form.locator('input[name=name]').fill('Test')
    form.locator('input[name=email]').fill('test@example.invalid')
    form.locator('.it-help-link').click()
    callback=dialog.locator('form:visible')
    callback.locator('input[name=phone_local]').fill('600000000')
    before=len(posted)
    callback.locator('button.it-primary').click()
    assert len(posted)==before
    assert callback.locator('textarea').input_value()=='Cold draft'
    asleep['value']=False
    dialog.locator('.it-ref').wait_for(timeout=20000)
    assert len(posted)==before+1 and posted[-1][0]=='/api/it/request-v4/'
    assert posted[-1][1]['details']==['Cold draft']
    ctx.close()
    print('Cold first visit: form accessible, queued request sent exactly once after server recovery',flush=True)
    browser.close()
    assert not errors,errors
    print('PASS: V3 forms and compatibility; no live writes',flush=True)
