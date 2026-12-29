"""Client route rejection, online alternative and unavailable-provider fallback.
Synthetic same-origin requests only; never send real client addresses."""
import json
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from playwright.sync_api import sync_playwright, expect

base = os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1','localhost')
langdir=Path(__file__).resolve().parents[1]/'src/i18n/locales'
today=datetime.now(ZoneInfo("Europe/Madrid")).date()
day=(today+timedelta(days=2)).isoformat()
email='route@example.invalid'
profile=dict(name='Synthetic Client',saveAddress=True,address=dict(
    city='Sabadell',province='Barcelona',street='Synthetic street',street_number='12',address_kind='house'))

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),
        args=['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
    for width,lang in [(1440,'ru'),(390,'es'),(320,'de'),(390,'uk'),(768,'en')]:
        ctx=browser.new_context(viewport={'width':width,'height':900},reduced_motion='reduce')
        ctx.add_init_script(f"localStorage.setItem('i18nextLng','{lang}')")
        ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
        errors=[]; posts=[]; state={'rejection':True}
        strings=json.loads((langdir/(lang+'.json')).read_text())['it']
        def handle(r):
            url=urlparse(r.request.url)
            path=url.path
            if r.request.method=='POST':
                assert path=='/api/it/request-v4/',path
                fields={k:v[0] for k,v in parse_qs(r.request.post_data or '',keep_blank_values=True).items()}
                posts.append(fields)
                if state['rejection'] and fields['mode']=='visit':
                    return r.fulfill(status=409,json={'fields':['preferred'],'errors':{'preferred':'routeTooFar'}})
                return r.fulfill(status=201,json={'reference':'12345678-0000-0000-0000-000000000000',
                    'routingState':'fallback' if fields['mode']=='visit' else ''})
            if path=='/api/it/availability/':
                q=parse_qs(url.query)
                return r.fulfill(json={'days':{day:['09:00','10:00']} if day.startswith(q['month'][0]) else {},
                    'duration':120,'today':today.isoformat(),'routing':q.get('mode')==['visit'],'routingProvider':'tmb'})
            data={
                '/api/it/':dict(csrf='synthetic',services=[dict(id=1,title='Test service',audience='both',skills=['Networks'],examples=[])],
                    cases=[],slots=[],reviews=[],languages=['ru','uk','es','de','en'],page=None,requestVersion=2,
                    requestFormVersion=3,bookingVersion=1,bookingProtectionVersion=1,profileVersion=1,routingEnabled=True,routingProvider='tmb'),
                '/api/it/mine/':dict(email=email,items=[],profile=profile),
            }
            return r.fulfill(json=data[path]) if path in data else r.fulfill(status=404,json={})
        ctx.route('**/api/**',handle)
        page=ctx.new_page()
        page.on('pageerror',lambda e: errors.append(str(e)))
        dialog=page.locator('.it-page dialog[open]')
        form=dialog.locator('.it-form:visible')
        def prepare():
            page.goto(base+'/it?book=1',wait_until='domcontentloaded')
            expect(form.locator('input[name=name]')).to_have_value('Synthetic Client',timeout=20000)
            form.locator('select[name=service]').select_option('1')
            form.locator('select[name=mode]').select_option('visit')
            expect(form.locator('input[name=street]')).to_have_value('Synthetic street')
            form.locator('textarea[name=details]').fill('Synthetic request')
            expect(form.get_by_text(strings['routePending'],exact=True)).to_be_visible()
            expect(form.get_by_text(strings['routeTmbAttribution'],exact=True)).to_be_visible()
            form.locator('.it-date-toggle').click()
            if day[:7]!=today.isoformat()[:7]:
                form.locator('.it-month-bar button').last.click()
            form.locator('.it-days button:not([disabled])').first.click()
            form.locator('.it-calendar-done').click()
            expect(form.locator('button.it-primary')).to_be_enabled()
        prepare()
        form.locator('button.it-primary').click()
        online=form.locator('.it-route-online')
        expect(online).to_be_visible(timeout=10000)
        expect(form.get_by_text(strings['validation']['routeTooFar'],exact=True)).to_be_visible()
        assert len(posts)==1
        assert dialog.locator('.it-ref').count()==0
        online.click()
        expect(form.locator('select[name=mode]')).to_have_value('remote')
        expect(form.locator('input[name=street]')).to_have_count(0)
        expect(form.locator('textarea[name=details]')).to_have_value('Synthetic request')
        expect(form.locator('button.it-primary')).to_be_enabled()
        assert len(posts)==1 # switching format is not a submission
        form.locator('button.it-primary').click()
        expect(dialog.locator('.it-ref')).to_be_visible()
        assert posts[-1]['mode']=='remote' and 'street' not in posts[-1]
        expect(dialog.get_by_text(strings['routeFallback'],exact=True)).to_have_count(0)
        # When the provider cannot verify a route, the approved fallback is
        # distinctly visible in the successful receipt.
        state['rejection']=False
        prepare()
        form.locator('button.it-primary').click()
        expect(dialog.get_by_text(strings['routeFallback'],exact=True)).to_be_visible()
        assert len(posts)==3 and posts[-1]['mode']=='visit'
        assert dialog.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        # Other provinces: a clear notice and two ways forward, never a visit.
        prepare()
        province=form.locator('input[name=province]')
        note=form.locator('.it-area-note')
        for name in ('Girona','Lleida','Tarragona'):
            province.fill(name)
            expect(note).to_have_count(0)
        province.fill('Madrid')
        expect(note.get_by_text(strings['areaTitle'],exact=True)).to_be_visible()
        expect(form.locator('button.it-primary')).to_be_disabled()
        assert dialog.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        if os.environ.get('AREA_SHOTS'):
            note.scroll_into_view_if_needed()
            page.screenshot(path=f"{os.environ['AREA_SHOTS']}/{width}-{lang}.png")
        note.get_by_role('button',name=strings['callback'],exact=True).click()
        expect(dialog.get_by_text(strings['callbackIntro'],exact=True)).to_be_visible()
        expect(form.locator('textarea[name=details]')).to_have_value('Synthetic request')
        form.locator('.it-return-form').click()
        province.fill('Bcn')
        expect(note).to_have_count(0)
        form.locator('button.it-primary').click()
        expect(form.get_by_text(strings['validation']['provinceUnknown'],exact=True)).to_be_visible()
        province.fill('Valencia')
        note.get_by_role('button',name=strings['routeOnline'],exact=True).click()
        expect(form.locator('select[name=mode]')).to_have_value('remote')
        expect(note).to_have_count(0)
        expect(form.locator('button.it-primary')).to_be_enabled()
        assert len(posts)==3
        assert not errors,errors
        ctx.close()
        print('Transit routing:',width,lang,flush=True)
    browser.close()
    print('PASS: rejected trip, explicit online switch, preserved draft and fallback in five locales',flush=True)
