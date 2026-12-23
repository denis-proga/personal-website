"""Actual cabinet settings UI, isolated synthetic backend; no real mail."""
import os
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright, expect

base=os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1','localhost')
cases=[(1440,'ru'),(768,'en'),(390,'es'),(320,'de'),(390,'uk')]

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),
        args=['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
    for width,lang in cases:
        ctx=browser.new_context(viewport={'width':width,'height':844},reduced_motion='reduce')
        ctx.add_init_script(f"localStorage.setItem('i18nextLng','{lang}')")
        ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
        state={'it':{'reminder':True,'review':True,'reminderHours':24,'remindersEnabled':True,'enabled':True},
               'lessons':{'reminder':True,'review':True,'reminderHours':12,'remindersEnabled':False,'enabled':True}}
        subscribed={'value':False}; posts=[]; version={'value':1}; errors=[]
        def handler(r):
            path=urlparse(r.request.url).path
            scope='it' if path.startswith('/api/it/') else 'lessons'
            if path==f'/api/{scope}/cabinet/':
                data=dict(scope=scope,csrf='token-'+scope,email=scope+'@example.invalid',name='Client',
                    now=datetime.now(timezone.utc).isoformat(),items=[],profile=None,subscribed=scope=='lessons' and subscribed['value'])
                if version['value']:
                    data['notificationVersion']=1;data['notifications']=state[scope].copy()
                r.fulfill(json=data);return
            if path==f'/api/{scope}/notifications/' and r.request.method=='POST':
                fields={k:v[0] for k,v in parse_qs(r.request.post_data or '',keep_blank_values=True).items()}
                assert r.request.headers.get('x-csrftoken')=='token-'+scope
                expected={'reminder','review'} if scope=='it' else {'reminder','review','newsletter'}
                if version['value']==2:expected|={'important','reply'}
                assert set(fields)==expected
                posts.append((scope,fields));state[scope].update({k:fields[k]=='true' for k in ('reminder','review','important','reply') if k in fields})
                if scope=='lessons':subscribed['value']=fields['newsletter']=='true'
                r.fulfill(json={'ok':True});return
            r.fulfill(status=404,json={})
        ctx.route('**/api/**',handler)
        page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
        for scope in ('it','lessons'):
            page.goto(base+'/'+scope+'/account?tab=notifications',wait_until='domcontentloaded')
            panel=page.locator('.cab-mail-preferences')
            expect(panel).to_be_visible(timeout=20000)
            expect(page.locator('.cab-mail-recipient')).to_contain_text(scope+'@example.invalid')
            expect(page.locator('.cab-mail-always')).to_have_count(2)
            toggles=panel.locator('input[type=checkbox]')
            expect(toggles).to_have_count(2 if scope=='it' else 3)
            assert toggles.first.is_checked() and toggles.nth(1).is_checked()
            assert str(state[scope]['reminderHours']) in panel.inner_text()
            toggles.first.uncheck();toggles.nth(1).uncheck()
            if scope=='lessons':toggles.nth(2).check()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
            panel.locator('button[type=submit]').click()
            expect(panel).to_be_visible(timeout=20000)
            expect(toggles.first).not_to_be_checked(timeout=10000)
            expect(toggles.nth(1)).not_to_be_checked()
            assert len(posts)==(1 if scope=='it' else 2)
            page.reload(wait_until='domcontentloaded')
            expect(panel).to_be_visible(timeout=20000)
            expect(toggles.first).not_to_be_checked()
            if scope=='lessons':expect(toggles.nth(2)).to_be_checked()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
            if width==1440 and scope=='it':
                directory=os.environ.get('MAIL_SCREENSHOT_DIR')
                if directory:
                    os.makedirs(directory,exist_ok=True)
                    page.screenshot(path=os.path.join(directory,'it.png'),full_page=True)
            print('Notifications:',scope,width,lang,flush=True)
        assert not errors,errors
        # Older backend does not expose a useless IT settings tab; no
        # fabricated writes during overlapping deployments.
        version['value']=0
        page.goto(base+'/it/account',wait_until='domcontentloaded')
        expect(page.locator('.cab-nav button')).to_have_count(3,timeout=20000)
        assert len(posts)==2
        # The new settings expose only meaningful switches, while both scopes
        # keep their own choices. Verify the extended form and the old fallback.
        version['value']=2
        for scope in ('it','lessons'):
            state[scope].update(important=True,reply=False,reminder=True,review=False)
            page.goto(base+'/'+scope+'/account?tab=notifications',wait_until='domcontentloaded')
            panel=page.locator('.cab-mail-preferences')
            expect(panel).to_be_visible(timeout=20000)
            expect(panel.locator('.cab-mail-always')).to_have_count(2)
            toggles=panel.locator('input[type=checkbox]')
            expect(toggles).to_have_count(4)
            assert toggles.first.is_checked()
            assert toggles.nth(2 if scope=='it' else 1).is_checked()
            toggles.first.uncheck()
            if scope=='it':toggles.nth(1).check()
            panel.locator('button[type=submit]').click()
            expect(toggles.first).not_to_be_checked(timeout=10000)
            expect(panel).to_be_visible(timeout=20000)
            assert state[scope]['important'] is False
            assert state[scope]['reply']==(scope=='it')
            assert state[scope]['reminder'] is True
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
        assert len(posts)==4
        ctx.close()
    print('PASS: both scopes, five locales, 320–1440 px, saved settings and older server fallback')
    browser.close()
