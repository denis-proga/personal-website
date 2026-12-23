"""Address suggestions with a synthetic provider, offline fallback, and no mutations."""
import os
from urllib.parse import urlparse, parse_qs

from playwright.sync_api import sync_playwright, expect

base = os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1','localhost')
email = 'location@example.invalid'
address = dict(city='Sabadell',province='Barcelona',street='Synthetic street',
               street_number='12',address_kind='house')
profile = dict(name='Synthetic Client',phone='+34 612 345 678',language='es',
               saveAddress=True,address=address)
city = dict(name='Sabadell',country='ES',province='Barcelona',region='Cataluña',
            city='Sabadell',cityToken='synthetic-token',attribution='© OpenStreetMap contributors',
            street='',streetNumber='',postalCode='')
street = dict(**{**city,'name':'Carrer de Prova','street':'Carrer de Prova','cityToken':''})
building = {**street,'streetNumber':'75','postalCode':'08201'}
province = {**city,'name':'Barcelona','city':'','region':'','cityToken':''}
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),
        args=['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle',
              '--use-angle=swiftshader','--enable-unsafe-swiftshader'])
    for width,locale in [(1440,'ru'),(390,'es'),(320,'de')]:
        ctx = browser.new_context(viewport={'width':width,'height':900},
                                  reduced_motion='reduce',has_touch=width<500)
        ctx.add_init_script(f"localStorage.setItem('i18nextLng','{locale}')")
        ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
        posts=[]
        enabled=True
        def handle(r):
            path=urlparse(r.request.url).path
            if r.request.method=='POST':
                assert path=='/api/it/location-search/',path
                fields={k:v[0] for k,v in parse_qs(r.request.post_data or '',keep_blank_values=True).items()}
                assert r.request.headers.get('x-csrftoken')=='location-token'
                expected={'q','kind','country','lang'}
                if fields['kind']=='city':
                    expected.add('province')
                if fields['kind'] in ('street','number'):
                    expected.update(('city','province','cityToken'))
                    assert fields['city']=='Sabadell'
                    assert fields['province']=='Barcelona'
                    assert fields['cityToken'] in ('synthetic-token','')
                if fields['kind']=='number':
                    expected.add('street')
                    assert fields['street']=='Carrer de Prova'
                assert set(fields)==expected,fields
                assert fields['country']=='ES' and fields['lang']=='es'
                posts.append(fields)
                if fields['q']=='Missing':
                    r.fulfill(json={'status':'ok','results':[]})
                elif fields['q']=='Offline':
                    r.fulfill(status=503,json={'status':'unavailable','results':[]})
                else:
                    rows=([city,{**city,'name':'Rejected','country':'US'}] if fields['kind']=='city' else
                          [province] if fields['kind']=='province' else
                          [{**building,'name':'75'}] if fields['kind']=='number' else
                          [building] if '75' in fields['q'] else [street])
                    r.fulfill(json={'status':'ok','results':rows})
                return
            payloads={
                '/api/it/':dict(csrf='location-token',services=[dict(id=1,title='Test service',audience='both',skills=['Networks'],examples=[])],
                    cases=[],slots=[],reviews=[],languages=['en'],page=None,requestVersion=2,
                    requestFormVersion=3,bookingVersion=1,profileVersion=1,locationSearchVersion=2 if enabled else 0),
                '/api/it/mine/':dict(email=email,items=[],profile=profile),
                '/api/it/cabinet/':dict(scope='it',csrf='location-token',email=email,
                    name=profile['name'],now='2030-01-07T09:00:00+00:00',subscribed=False,
                    items=[],profile=profile,locationSearchVersion=2 if enabled else 0),
            }
            if path in payloads:r.fulfill(json=payloads[path])
            else:r.fulfill(status=404,json={})
        ctx.route('**/api/**',handle)
        page=ctx.new_page()
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(base+'/it?book=1',wait_until='domcontentloaded')
        form=page.locator('.it-page dialog[open] .it-form:visible')
        expect(form.locator('input[name=name]')).to_have_value('Synthetic Client',timeout=20000)
        form.locator('select[name=mode]').select_option('visit')
        city_input=form.locator('input[name=city]')
        street_input=form.locator('input[name=street]')
        expect(city_input).to_have_value('Sabadell')
        expect(city_input).to_have_attribute('role','combobox')
        expect(street_input).to_have_value('Synthetic street')
        city_input.focus()
        page.wait_for_timeout(650)
        assert not posts,posts
        city_input.fill('Sa')
        page.wait_for_timeout(650)
        assert not posts
        city_input.fill('Sab')
        city_input.fill('Saba')
        option=page.locator('.location-option')
        expect(option).to_have_count(1)
        assert len(posts)==1 and posts[0]['q']=='Saba',posts
        expect(option.locator('strong')).to_have_text('Sabadell')
        city_input.press('ArrowDown')
        expect(option).to_have_attribute('aria-selected','true')
        city_input.press('Enter')
        expect(city_input).to_have_value('Sabadell')
        expect(form.locator('input[name=province]')).to_have_value('Barcelona')
        expect(option).to_have_count(0)
        expect(form.locator('input[name=street_number]')).to_have_value('12')
        locked_country=form.locator('.it-address input.dc-locked-value')
        locked_email=form.locator('input.dc-locked-value[type=email]')
        expect(locked_country).to_be_disabled()
        expect(locked_email).to_be_disabled()
        assert form.evaluate("el=>new FormData(el).get('email')")==email
        assert form.evaluate("el=>new FormData(el).getAll('email').length")==1
        for locked in (locked_country,locked_email):
            locked.evaluate('el=>el.focus()')
            assert not locked.evaluate('el=>document.activeElement===el')
        # All editable controls share a single 1px amber focus border.
        for control in (city_input,form.locator('input[name=province]'),
                        street_input,form.locator('input[name=street_number]'),
                        form.locator('textarea[name=details]'), form.locator('input[name=name]'),
                        form.locator('select[name=mode]'),form.locator('select[name=service]')):
            control.focus()
            style=control.evaluate("el=>{const s=getComputedStyle(el);return [s.borderTopWidth,s.borderTopColor,s.outlineColor,s.outlineOffset]}")
            assert style[:2]==['1px','rgb(255, 175, 105)'],style
            assert style[2]=='rgba(0, 0, 0, 0)' and style[3]=='0px',style
        # Custom building list, including native form serialization and
        # conditional fields. Escape only closes the open list.
        building_trigger=form.locator('.building-trigger')
        building_trigger.click()
        menu=form.locator('.building-options')
        expect(menu).to_be_visible()
        expect(menu.locator('[aria-selected=true]')).to_have_count(1)
        if width<500: menu.get_by_role('option').nth(1).tap()
        else: menu.get_by_role('option').nth(1).click()
        expect(form.locator('input[name=floor]')).to_be_visible()
        form.locator('input[name=floor]').fill('2')
        assert form.evaluate("el=>new FormData(el).get('address_kind')")=='apartment'
        building_trigger.press('ArrowDown')
        expect(menu).to_be_visible()
        style=building_trigger.evaluate("el=>{const s=getComputedStyle(el);return [s.borderTopWidth,s.borderTopColor,s.outlineColor,s.outlineOffset]}")
        assert style==['1px','rgb(255, 175, 105)','rgba(0, 0, 0, 0)','0px'],style
        house_option=menu.get_by_role('option').nth(0)
        apartment_option=menu.get_by_role('option').nth(1)
        building_trigger.press('Home')
        expect(building_trigger).to_have_attribute('aria-activedescendant',house_option.get_attribute('id'))
        # A pointer crossing the menu (including browser-generated hover after
        # layout/scroll changes) must never steal a keyboard selection.
        if width>=500:
            page.mouse.move(1,1)
            apartment_option.hover()
            expect(building_trigger).to_have_attribute('aria-activedescendant',house_option.get_attribute('id'))
        building_trigger.press('Enter')
        expect(form.locator('input[name=floor]')).to_have_count(0)
        assert form.evaluate("el=>new FormData(el).get('address_kind')")=='house'
        assert not form.evaluate("el=>new FormData(el).has('floor')")
        # End and Escape must not change the stored value until committed.
        building_trigger.press('ArrowDown')
        building_trigger.press('End')
        expect(building_trigger).to_have_attribute('aria-activedescendant',menu.get_by_role('option').nth(2).get_attribute('id'))
        building_trigger.press('Escape')
        assert form.evaluate("el=>new FormData(el).get('address_kind')")=='house'
        expect(menu).to_be_hidden()
        expect(form).to_be_visible()
        # Province, whole address and number are separate searches.
        province_input=form.locator('input[name=province]')
        province_input.fill('Barc')
        expect(option).to_have_count(1)
        option.click()
        expect(province_input).to_have_value('Barcelona')
        street_input.fill('Prov 75')
        expect(option).to_have_count(1)
        if width<500:option.tap()
        else:option.click()
        expect(street_input).to_have_value('Carrer de Prova')
        expect(form.locator('input[name=street_number]')).to_have_value('75')
        expect(form.locator('input[name=postal_code]')).to_have_value('08201')
        assert len(posts)==3,posts
        number_input=form.locator('input[name=street_number]')
        number_input.fill('7')
        expect(option).to_have_count(1)
        expect(option.locator('strong')).to_have_text('75')
        if width<500:option.tap()
        else:option.click()
        expect(number_input).to_have_value('75')
        assert posts[-1]['kind']=='number'
        # Packed address components remain separate in the submitted form.
        assert form.evaluate("el=>Object.fromEntries(new FormData(el))")['street']=='Carrer de Prova'
        assert form.evaluate("el=>new FormData(el).get('street_number')")=='75'
        # If only the street is known, preserve the explicitly typed number
        # as manual input rather than inventing a provider-verified building.
        street_input.fill('Prov 98')
        expect(option).to_have_count(1)
        option.click()
        expect(street_input).to_have_value('Carrer de Prova')
        expect(number_input).to_have_value('98')
        expect(form.locator('input[name=postal_code]')).to_have_value('')
        # The input does not close the booking modal when escaping suggestions.
        city_input.fill('Sab')
        expect(option).to_have_count(1)
        city_input.press('Escape')
        expect(option).to_have_count(0)
        expect(form).to_be_visible()
        city_input.fill('Missing')
        expect(page.locator('.location-message')).to_be_visible()
        page.wait_for_timeout(700)
        expect(option).to_have_count(0)
        city_input.press('Tab')
        city_input.focus()
        previous_count=len(posts)
        page.wait_for_timeout(650)
        assert len(posts)==previous_count
        city_input.fill('Offline')
        page.wait_for_timeout(750)
        expect(page.locator('.location-message')).to_be_visible()
        expect(city_input).to_have_value('Offline')
        assert posts[-1]['q']=='Offline',posts
        form.locator('.location-manual').click()
        expect(city_input).not_to_have_attribute('role','combobox')
        before=len(posts)
        city_input.fill('Manual town')
        page.wait_for_timeout(650)
        assert len(posts)==before
        expect(street_input).to_have_value('Carrer de Prova')
        expect(form.locator('input[name=street_number]')).to_have_value('98')
        assert form.locator('.it-address').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        form.locator('.location-manual').click()
        expect(city_input).to_have_attribute('role','combobox')
        page.wait_for_timeout(650)
        assert len(posts)==before
        # Account profile: stored address is not searched or modified.
        page.goto(base+'/it/account',wait_until='domcontentloaded')
        expect(page.locator('.cab-nav button').nth(2)).to_be_visible(timeout=20000)
        page.locator('.cab-nav button').nth(2).click()
        form=page.locator('.cab-profile')
        city_input=form.locator('input[name=city]')
        expect(city_input).to_have_value('Sabadell')
        expect(city_input).to_have_attribute('role','combobox')
        page.wait_for_timeout(650)
        assert len(posts)==before
        city_input.fill('Saba')
        expect(option).to_have_count(1)
        option.click()
        expect(city_input).to_have_value('Sabadell')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
        # Missing API configuration preserves the native fields and draft.
        enabled=False
        page.goto(base+'/it?book=1',wait_until='domcontentloaded')
        form=page.locator('.it-page dialog[open] .it-form:visible')
        expect(form.locator('input[name=name]')).to_have_value('Synthetic Client',timeout=20000)
        form.locator('select[name=mode]').select_option('visit')
        city_input=form.locator('input[name=city]')
        expect(city_input).to_have_value('Sabadell')
        expect(city_input).not_to_have_attribute('role','combobox')
        expect(form.locator('input[name=street]')).to_have_value('Synthetic street')
        assert not errors,errors
        ctx.close()
        print('Location autocomplete:',width,locale,flush=True)
    # Simulate a genuinely cold server: hold both catalogue and private
    # account reads while the visitor fills the form, then resolve in flight.
    ctx = browser.new_context(viewport={'width':1440,'height':900},reduced_motion='reduce')
    ctx.add_init_script("localStorage.setItem('i18nextLng','en')")
    ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
    waiting={}; posts=[]
    def cold_handler(r):
        path=urlparse(r.request.url).path
        if path in ('/api/it/','/api/it/mine/'):
            waiting[path]=r
        elif path=='/api/it/location-search/' and r.request.method=='POST':
            posts.append(parse_qs(r.request.post_data or ''))
            r.fulfill(json={'status':'ok','results':[city]})
        else:r.fulfill(status=404,json={})
    ctx.route('**/api/**',cold_handler)
    page=ctx.new_page()
    page.goto(base+'/it?book=1',wait_until='domcontentloaded')
    form=page.locator('.it-page dialog[open] .it-form:visible')
    form.locator('select[name=mode]').select_option('visit')
    city_input=form.locator('input[name=city]')
    expect(form.locator('.location-controls')).to_contain_text('Connecting address search')
    form.locator('input[name=name]').fill('Typed client')
    form.locator('textarea[name=details]').fill('Typed task')
    form.locator('input[name=province]').fill('Barcelona')
    form.locator('select[name=address_kind]').select_option('house')
    form.locator('input[name=rememberProfile]').check()
    city_input.fill('Saba')
    city_input.evaluate("el=>el.dataset.keepNode='yes'")
    city_input.press('Enter')
    expect(form).to_be_visible()
    assert not posts
    waiting['/api/it/'].fulfill(json=dict(csrf='location-token',services=[dict(id=1,title='Test service',audience='both',skills=['Networks'],examples=[])],
        cases=[],slots=[],reviews=[],languages=['en'],page=None,requestVersion=2,
        requestFormVersion=3,bookingVersion=1,profileVersion=1,locationSearchVersion=2))
    expect(city_input).to_have_attribute('role','combobox')
    expect(city_input).to_be_focused()
    expect(city_input).to_have_attribute('data-keep-node','yes')
    expect(city_input).to_have_value('Saba')
    expect(page.locator('.location-option')).to_have_count(1)
    waiting['/api/it/mine/'].fulfill(json=dict(email=email,items=[],profile=profile))
    expect(form.locator('input.dc-locked-value[type=email]')).to_have_value(email)
    expect(city_input).to_have_value('Saba')
    expect(form.locator('input[name=name]')).to_have_value('Typed client')
    expect(form.locator('textarea[name=details]')).to_have_value('Typed task')
    expect(form.locator('input[name=rememberProfile]')).to_be_checked()
    assert len(posts)==1
    # Clicking/dragging outside an editing dialog cannot discard the draft.
    page.mouse.click(10,10)
    expect(form).to_be_visible()
    expect(city_input).to_have_value('Saba')
    ctx.close()
    print('Cold server and late account response keep the draft, focused input and dropdown',flush=True)
    browser.close()
