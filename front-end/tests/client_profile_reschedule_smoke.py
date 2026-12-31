"""Private profile defaults and IT transfers; synthetic traffic only."""
import os
from urllib.parse import urlparse, parse_qs

from playwright.sync_api import sync_playwright, expect

base = os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1','localhost')
email='profile@example.invalid'
original='2030-01-09T09:00:00+00:00'
target='2030-01-10T09:00:00+00:00'
now='2030-01-07T09:00:00+00:00'
address=dict(city='Sabadell',province='Barcelona',street='Synthetic street',street_number='12',address_kind='house')
profile=dict(name='Synthetic Client',phone='+34 612 345 678',language='es',saveAddress=True,address=address)
appointment=dict(kind='it',id='move-test',status='confirmed',group='upcoming',
    start=original,end='2030-01-09T12:00:00+00:00',duration=180,created=now,
    canCancel=True,canMove=True,moveSupported=True,canReview=False,review='',
    mode='visit',consultationMode='',serviceTitle='Test IT service',name='Previous client name',
    details='OLD PRIVATE TASK',address=address)
def check_consent_layout(form, time_section=False):
    """Ensure the native checkbox and its label stay aligned on every size."""
    row=form.locator('.it-remember')
    checkbox=row.locator('input[type=checkbox]')
    label=row.locator('span')
    expect(row).to_be_visible()
    a,b,c,parent=(el.bounding_box() for el in (checkbox,label,row,form.locator('.it-form-fields')))
    assert abs(a['height']-17)<1.1 and abs(a['width']-17)<1.1,a
    assert abs(a['y']+a['height']/2-b['y']-b['height']/2)<1.1,(a,b)
    assert abs(c['x']+c['width']/2-parent['x']-parent['width']/2)<1.1,(c,parent)
    assert a['x']>=parent['x']-1 and b['x']+b['width']<=parent['x']+parent['width']+1
    if time_section:
        section=form.locator('.it-time-section')
        expect(section.locator('.it-date-toggle')).to_be_visible()
        divider=section.bounding_box()
        assert divider['y']>=c['y']+c['height']+8,(c,divider)
        assert abs(divider['width']-parent['width'])<1.1
        assert section.evaluate("el=>getComputedStyle(el).borderTopWidth")=='1px'

    # Native consent is still unchecked initially, editable by clicking its text.
    expect(checkbox).not_to_be_checked()
    label.click()
    expect(checkbox).to_be_checked()
    label.click()
    expect(checkbox).not_to_be_checked()

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),
        args=['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
    for theme,width,locale in [('it',1440,'ru'),('it',320,'de')]:
        ctx=browser.new_context(viewport={'width':width,'height':900},reduced_motion='reduce')
        ctx.add_init_script(f"localStorage.setItem('i18nextLng','{locale}')")
        ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
        state=dict(profile=dict(profile),item=dict(appointment),conflict=True,posts=[],availability=0)
        def handle(r):
            url=urlparse(r.request.url)
            path=url.path
            if r.request.method=='POST':
                fields={k:v[0] for k,v in parse_qs(r.request.post_data or '',keep_blank_values=True).items()}
                assert r.request.headers.get('x-csrftoken')=='profile-token'
                state['posts'].append((path, fields))
                if path=='/api/it/profile/':
                    if fields['action']=='clearAddress':
                        state['profile'].update(saveAddress=False,address={})
                    else:
                        state['profile'].update(name=fields['name'],phone=fields['phone'],language=fields['language'],
                            saveAddress=fields['saveAddress']=='true',address={k:fields[k] for k in address if fields.get(k)})
                    r.fulfill(json={'ok':True});return
                if path=='/api/it/move/move-test/':
                    assert fields=={'preferred':'2030-01-10 10:00','expectedStart':original,'expectedDuration':'180'},fields
                    if state['conflict']:
                        state['conflict']=False
                        r.fulfill(status=409,json={'code':'moveTimeUnavailable'});return
                    state['item'].update(start=target,end='2030-01-10T12:00:00+00:00')
                    r.fulfill(json={'ok':True});return
                raise AssertionError(path)
            if path=='/api/it/move/move-test/availability/':
                state['availability']+=1
                month=parse_qs(url.query)['month'][0]
                r.fulfill(json=dict(days={'2030-01-10':['10:00','10:15']} if month=='2030-01' else {},
                    duration=180,expectedStart=state['item']['start'],expectedDuration=180));return
            payloads={
                '/api/it/cabinet/':dict(scope='it',csrf='profile-token',email=email,name=state['profile']['name'],now=now,subscribed=False,items=[state['item']],profile=state['profile']),
                '/api/lessons/session/':dict(csrf='lesson-token',email='lesson@example.invalid',bookings=[],profile=dict(name='Lesson Client',phone='',language='en',saveAddress=False,address={})),
                '/api/lessons/':dict(directions=[dict(id=i,source=source,target='es',intro='Test lesson',exercises=[]) for i,source in enumerate(('en','ru','uk','de'),1)],reviews=[],slots=[],lessonBookingVersion=1,closedPairs=[]),
                '/api/it/mine/':dict(email=email,items=[],profile=state['profile']),
                '/api/it/':dict(csrf='profile-token',services=[dict(id=1,title='Test service',audience='both',skills=['Networks'],examples=[])],
                    cases=[],slots=[],reviews=[],languages=['en'],page=None,requestVersion=2,requestFormVersion=3,bookingVersion=1,profileVersion=1),
            }
            r.fulfill(json=payloads[path]) if path in payloads else r.fulfill(status=404,json={})
        ctx.route('**/api/**',handle)
        page=ctx.new_page()
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(base+'/it/account',wait_until='domcontentloaded')
        card=page.locator('.cab-booking');expect(card).to_have_count(1,timeout=20000)
        card.locator('button').nth(1).click()
        dialog=page.locator('.cab-dialog[open]')
        times=dialog.locator('.cab-move-times button')
        expect(times).to_have_count(2)
        expect(dialog.locator('.cab-dialog-actions button').last).to_be_disabled()
        times.first.click()
        expect(dialog.locator('.cab-dialog-actions button').last).to_be_enabled()
        dialog.locator('.cab-dialog-actions button').last.click()
        expect(dialog.locator('[role=alert]')).to_be_visible()
        expect(times).to_have_count(2)
        assert state['item']['start']==original
        assert state['availability']>=2
        times.first.click()
        dialog.locator('.cab-dialog-actions button').last.click()
        expect(dialog).to_have_count(0)
        expect(card).to_have_count(1)
        assert state['item']['start']==target
        page.locator('.cab-nav button').nth(2).click()
        form=page.locator('.cab-profile')
        expect(form.locator('input[name=name]')).to_have_value('Synthetic Client')
        expect(form.locator('input[name=verifiedEmail]')).to_be_disabled()
        expect(form.locator('input[name=street]')).to_have_value('Synthetic street')
        form.locator('input[name=name]').fill('Unsaved Client')
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(form.locator('input[name=name]')).to_have_value('Unsaved Client')
        assert state['profile']['name']=='Synthetic Client'
        form.locator('input[name=name]').fill('Updated Client')
        form.locator('input[name=street]').fill('Updated street')
        form.locator('select[name=language]').select_option('de')
        form.locator('button[type=submit]').click()
        expect(form.locator('input[name=name]')).to_have_value('Updated Client')
        expect(form.locator('input[name=street]')).to_have_value('Updated street')
        assert state['profile']['name']=='Updated Client'
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
        # Opening a new request never replays the prior appointment or its task.
        page.goto(base+'/it?book=1',wait_until='domcontentloaded')
        inquiry=page.locator('.it-page dialog[open] .it-form:visible')
        expect(inquiry.locator('input[name=name]')).to_have_value('Updated Client',timeout=20000)
        expect(inquiry.locator('input[name=email]')).to_have_value(email)
        expect(inquiry.locator('textarea[name=details]')).to_have_value('')
        expect(inquiry.locator('select[name=service]')).to_have_value('')
        expect(inquiry.locator('input[name=preferred]')).to_have_value('')
        check_consent_layout(inquiry, time_section=True)
        inquiry.locator('select[name=mode]').select_option('visit')
        expect(inquiry.locator('input[name=street]')).to_have_value('Updated street')
        expect(inquiry.locator('input[name=rememberProfile]')).not_to_be_checked()
        check_consent_layout(inquiry, time_section=True)
        inquiry.locator('input[name=street]').fill('One-time address')
        inquiry.locator('.it-help-link').click()
        callback=page.locator('.it-page dialog[open] .it-form:visible')
        expect(callback.locator('input[name=phone_local]')).to_have_value('612 345 678')
        expect(callback.locator('input[name=rememberProfile]')).not_to_be_checked()
        check_consent_layout(callback)
        # Browser drafts did not silently change the server profile.
        assert state['profile']['address']['street']=='Updated street'
        page.goto(base+'/lessons?book=1',wait_until='domcontentloaded')
        lesson=page.locator('.lessons-page dialog[open]')
        learner=lesson.locator('[data-field=person-0-name]')
        expect(learner).to_have_value('Lesson Client',timeout=20000)
        options=lesson.locator('.it-choice:has(input[name=who])')
        options.nth(1).click()
        expect(learner).to_have_value('')
        learner.fill('Synthetic child')
        options.first.click()
        expect(learner).to_have_value('Lesson Client')
        options.nth(1).click()
        expect(learner).to_have_value('Synthetic child')
        page.goto(base+'/it/account',wait_until='domcontentloaded')
        expect(page.locator('.cab-nav button').nth(2)).to_be_visible(timeout=20000)
        page.locator('.cab-nav button').nth(2).click()
        form.locator('.cab-danger').click()
        expect(form.locator('input[name=street]')).to_have_count(0)
        assert not state['profile']['address']
        assert state['profile']['name']=='Updated Client'
        assert len(state['posts'])==4,state['posts']
        assert not errors,errors
        assert 'Updated street' not in page.evaluate('JSON.stringify(localStorage)')
        ctx.close()
        print('Profile / transfer:',theme,width,locale,flush=True)
    browser.close()
