"""Both client login forms share the same UX. Synthetic local API only."""
import os
from urllib.parse import urlparse, parse_qs
from datetime import datetime, timezone
from playwright.sync_api import sync_playwright, expect

base = os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1','localhost')
email = 'client@example.invalid'
langs = ['ru','uk','en','es','de']

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),
        args=['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
    for service in ('it','lessons'):
        for width,lang in zip((1440,768,390,320,390),langs):
            ctx = browser.new_context(viewport={'width':width,'height':750},reduced_motion='reduce')
            ctx.add_init_script(f"localStorage.setItem('i18nextLng','{lang}')")
            ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
            status = {'email':'','calls':[]}
            errors=[]
            def api(r):
                path = urlparse(r.request.url).path
                if r.request.method=='POST':
                    fields=parse_qs(r.request.post_data or '')
                    status['calls'].append((path,fields))
                    if path==f'/api/{service}/login/':
                        assert fields['email']==[email] and fields['lang']==[lang]
                        r.fulfill(json={'ok':True,'retryAfter':60,'expiresIn':600})
                    elif path==f'/api/{service}/verify/' and fields['code']==['482913']:
                        status['email']=email
                        r.fulfill(json={'ok':True,'csrf':'new-csrf'})
                    elif path==f'/api/{service}/verify/':
                        r.fulfill(status=400,json={'ok':False,'code':'invalidCode'})
                    else:
                        r.fulfill(status=400,json={})
                    return
                payloads = {
                    '/api/it/': {'page':{'heading':'IT services','introduction':'Computer assistance','area':'Sabadell'},
                      'services':[{'id':1,'title':'Networking','audience':'both','skills':['Wi-Fi'],'examples':[]}],
                      'cases':[],'languages':langs,'slots':[],'reviews':[],'csrf':'fakecsrf','requestVersion':2,'requestFormVersion':3,'bookingVersion':1},
                    '/api/it/mine/':{'email':status['email'],'items':[]},
                    '/api/lessons/':{'directions':[{'id':1,'source':'en','target':'es','intro':'Lesson test','exercises':[]}],'slots':[],'reviews':[]},
                    '/api/lessons/session/':{'csrf':'new-csrf' if status['email'] else 'fakecsrf','email':status['email'],'bookings':[]},
                    f'/api/{service}/cabinet/':{'scope':service,'csrf':'new-csrf' if status['email'] else 'fakecsrf','email':status['email'],'name':'','subscribed':False,'items':[],'now':datetime.now(timezone.utc).isoformat()},
                }
                other_service='lessons' if service=='it' else 'it'
                if path==f'/api/{other_service}/cabinet/':
                    r.fulfill(json={'scope':other_service,'csrf':'other-token','email':'','name':'','subscribed':False,'items':[],'now':datetime.now(timezone.utc).isoformat()})
                elif path in payloads:r.fulfill(json=payloads[path])
                else:r.fulfill(status=404,json={})
            ctx.route('**/api/**',api)
            page=ctx.new_page()
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(base+'/'+service,wait_until='domcontentloaded')
            selector='.it-my-requests' if service=='it' else '.lesson-account-link'
            button=page.locator(selector)
            expect(button).to_be_enabled(timeout=20000)
            button.click()
            form=page.locator('.dc-auth')
            expect(form).to_be_visible(timeout=20000)
            expect(page.locator('.cabinet-page')).to_have_attribute('data-theme',service)
            assert '/'+service+'/account' in page.url
            email_field=form.locator('input[name=email]')
            email_field.fill(email)
            # Exercise Chromium's native autofill styling through the same
            # pseudo-state as choosing a saved address (no actual saved profile).
            assert email_field.get_attribute('autocomplete')=='email'
            cdp=ctx.new_cdp_session(page)
            cdp.send('DOM.enable')
            cdp.send('CSS.enable')
            document=cdp.send('DOM.getDocument')['root']['nodeId']
            node=cdp.send('DOM.querySelector',{'nodeId':document,'selector':'.dc-auth input[name=email]'})['nodeId']
            cdp.send('CSS.forcePseudoState',{'nodeId':node,'forcedPseudoClasses':['autofill']})
            colors=email_field.evaluate('''e=>{const s=getComputedStyle(e);return {
                autofill:e.matches(':autofill'),shadow:s.boxShadow,ink:s.webkitTextFillColor,
                value:e.value,outline:s.outlineStyle}}''')
            assert colors['autofill'],colors
            assert colors['value']==email,colors
            expected_background='rgb(32, 38, 35)' if service=='it' else 'rgb(255, 255, 255)'
            expected_ink='rgb(244, 243, 237)' if service=='it' else 'rgb(23, 46, 36)'
            assert expected_background in colors['shadow'] and 'inset' in colors['shadow'],colors
            assert colors['ink']==expected_ink,colors
            cdp.send('CSS.forcePseudoState',{'nodeId':node,'forcedPseudoClasses':[]})
            cdp.detach()
            def check_primary_hover():
                primary=form.locator('.dc-auth-primary')
                primary.hover()
                colors=primary.evaluate('''e=>{const s=getComputedStyle(e);return {
                    hover:e.matches(':hover'),ink:s.color,background:s.backgroundColor,
                    width:e.getBoundingClientRect().width,height:e.getBoundingClientRect().height,
                    radius:s.borderRadius,text:e.textContent.trim()}}''')
                assert colors['hover'] and colors['text'],colors
                assert colors['ink']==('rgb(39, 25, 11)' if service=='it' else 'rgb(255, 255, 255)'),colors
                assert colors['background']==('rgb(255, 194, 139)' if service=='it' else 'rgb(61, 108, 86)'),colors
                assert colors['radius']!='0px',colors
            check_primary_hover()
            form.locator('.dc-auth-primary').click()
            digits=form.locator('.dc-auth-digits input')
            expect(digits).to_have_count(6,timeout=20000)
            expect(form.locator('.dc-auth-secondary')).to_be_disabled()
            expect(form.locator('.dc-auth-primary')).to_be_disabled()
            assert form.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
            widths=digits.evaluate_all('els=>els.map(e=>e.getBoundingClientRect().width)')
            assert max(widths)-min(widths)<1, widths
            primary=form.locator('.dc-auth-primary').bounding_box()
            secondary=form.locator('.dc-auth-secondary').bounding_box()
            assert abs(primary['x']-secondary['x'])<1 and abs(primary['width']-secondary['width'])<1
            def paste(code):
                digits.first.evaluate("""(e,code)=>{const d=new DataTransfer();d.setData('text/plain',code);
                    e.dispatchEvent(new ClipboardEvent('paste',{clipboardData:d,bubbles:true,cancelable:true}));}""",code)
            paste('111111')
            form.locator('.dc-auth-primary').click()
            alert=page.locator('.cabinet-page .cab-notice')
            expect(alert).to_be_visible(timeout=10000)
            expect(form).to_be_visible()
            paste('482913')
            check_primary_hover()
            form.locator('.dc-auth-primary').click()
            expect(form).to_have_count(0,timeout=20000)
            expect(page.locator('.cabinet-page .cab-sidebar')).to_contain_text(email)
            assert len(status['calls'])==3,status
            assert not errors,errors
            # The other service requires a separate sign-in.
            page.goto(base+('/lessons' if service=='it' else '/it'),wait_until='domcontentloaded')
            other=page.locator('.lesson-account-link' if service=='it' else '.it-my-requests')
            expect(other).to_be_enabled(timeout=20000)
            other.click()
            expect(page.locator('.cabinet-page .dc-auth input[name=email]')).to_be_visible(timeout=20000)
            ctx.close()
            print('Client login and both-theme alignment:',service,width,lang,flush=True)
    browser.close()
