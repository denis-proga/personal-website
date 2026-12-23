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
            city='Sabadell',cityToken='synthetic-token',attribution='© OpenStreetMap contributors')
street = dict(**{**city,'name':'Rambla','cityToken':''})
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
                if fields['kind']=='street':
                    expected.update(('city','province','cityToken'))
                    assert fields['city']=='Sabadell'
                    assert fields['province']=='Barcelona'
                    assert fields['cityToken']=='synthetic-token'
                assert set(fields)==expected,fields
                assert fields['country']=='ES' and fields['lang']=='es'
                posts.append(fields)
                if fields['q']=='Missing':
                    r.fulfill(json={'status':'ok','results':[]})
                elif fields['q']=='Offline':
                    r.fulfill(status=503,json={'status':'unavailable','results':[]})
                else:
                    rows=[city,{**city,'name':'Rejected','country':'US'}] if fields['kind']=='city' else [street]
                    r.fulfill(json={'status':'ok','results':rows})
                return
            payloads={
                '/api/it/':dict(csrf='location-token',services=[dict(id=1,title='Test service',audience='both',skills=['Networks'],examples=[])],
                    cases=[],slots=[],reviews=[],languages=['en'],page=None,requestVersion=2,
                    requestFormVersion=3,bookingVersion=1,profileVersion=1,locationSearchVersion=int(enabled)),
                '/api/it/mine/':dict(email=email,items=[],profile=profile),
                '/api/it/cabinet/':dict(scope='it',csrf='location-token',email=email,
                    name=profile['name'],now='2030-01-07T09:00:00+00:00',subscribed=False,
                    items=[],profile=profile,locationSearchVersion=int(enabled)),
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
        street_input.fill('Ram')
        expect(option).to_have_count(1)
        if width<500:option.tap()
        else:option.click()
        expect(street_input).to_have_value('Rambla')
        assert len(posts)==2,posts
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
        expect(street_input).to_have_value('Rambla')
        expect(form.locator('input[name=street_number]')).to_have_value('12')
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
    browser.close()
