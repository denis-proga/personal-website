"""Private cabinet integration with intercepted synthetic data, never production."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import os

from playwright.sync_api import sync_playwright, expect

base = os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1','localhost')
now = datetime(2030,1,7,9,tzinfo=timezone.utc)
def date(days=0,hour=0):
    return (now+timedelta(days=days,hours=hour)).isoformat()

def item(kind, ident, **kw):
    default = dict(kind=kind,id=ident,status='confirmed',group='upcoming',
        start=date(2),end=date(2,1),duration=60,created=date(-2),canCancel=True,
        canMove=kind=='lesson',canReview=False,review='')
    if kind=='it':
        default.update(mode='advice',consultationMode='online',serviceTitle='Test IT service',
            name='Test client',details='PRIVATE-REQUEST',reply='PRIVATE-REPLY',address={})
    else:
        default.update(source='en',target='es',learner='PRIVATE-LEARNER',child=True,notes='PRIVATE-LESSON')
    return dict(default,**kw)

sample=[
    item('lesson','3',start=date(7,3),end=date(7,4)),
    item('it','late',start=date(0,6),end=date(0,7),canCancel=False),
    item('it','1',mode='remote',consultationMode='',start=date(4),end=date(4,2),duration=120),
    item('it','callback',start=None,end=None,duration=None,status='new',mode='callback',preferred='Tomorrow morning'),
    item('it','done',start=date(-3),end=date(-3,1),status='done',group='history',canCancel=False,canReview=True),
    item('it','cancelled',start=date(-2),end=date(-2,1),status='cancelled',group='history',canCancel=False)
]

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),
        args=['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
    for theme,width,lang in [('it',1440,'ru'),('lessons',1440,'en'),('it',390,'uk'),('lessons',320,'de'),('it',768,'es')]:
        ctx=browser.new_context(viewport={'width':width,'height':900},reduced_motion='reduce')
        ctx.add_init_script(f"localStorage.setItem('i18nextLng','{lang}')")
        ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
        state={'email':'test@example.invalid','items':[dict(i) for i in sample],'subscribed':False,'posts':[],'fail_read':False}
        def handler(r):
            path=urlparse(r.request.url).path
            if r.request.method=='POST':
                fields=parse_qs(r.request.post_data or '')
                assert r.request.headers.get('x-csrftoken')=='cabinet-token'
                state['posts'].append((path,fields))
                if path=='/api/lessons/logout/':
                    state['email']=''
                    r.fulfill(json={'csrf':'cabinet-token','ok':True});return
                if path=='/api/lessons/subscription/':
                    state['subscribed']=fields['enabled']==['true']
                    r.fulfill(json={'ok':True});return
                for i in state['items']:
                    if path==f"/api/it/cancel/{i['id']}/":
                        i.update(status='cancelled',group='history',canCancel=False)
                        r.fulfill(json={});return
                    if path==f"/api/it/reviews/submit/{i['id']}/":
                        assert fields['rating']==['2']
                        assert fields['displayMode']==['anonymous']
                        assert fields['consent']==['true']
                        assert fields['text']==['Synthetic review']
                        i.update(review='pending',canReview=False)
                        r.fulfill(status=201,json={});return
                    if path==f"/api/lessons/bookings/{i['id']}/" and fields['action']==['move']:
                        assert fields['slot']==['22']
                        i.update(start=date(10,4),end=date(10,5))
                        r.fulfill(json={'ok':True});return
                r.fulfill(status=400,json={});return
            payloads={
                '/api/lessons/cabinet/':dict(csrf='cabinet-token',email=state['email'],name='Test Client' if state['email'] else '',now=now.isoformat(),
                    subscribed=state['subscribed'],items=state['items'] if state['email'] else []),
                '/api/lessons/':dict(directions=[dict(id=1,source='en',target='es',intro='Test lesson',exercises=[])],
                    reviews=[],slots=[dict(id=22,start=date(10,4),duration=60)]),
                '/api/lessons/session/':dict(csrf='cabinet-token',email=state['email'],bookings=[]),
                '/api/it/mine/':dict(email=state['email'],items=[]),
                '/api/it/':dict(csrf='cabinet-token',services=[dict(id=1,title='Test service',audience='both',skills=['Networks'],examples=[])],
                    cases=[],slots=[],reviews=[],languages=['en'],page=None,requestVersion=2,requestFormVersion=3,bookingVersion=1),
            }
            if path=='/api/lessons/cabinet/' and state['fail_read']:
                r.fulfill(status=403,json={});return
            if path=='/api/lessons/cabinet/':
                payloads[path]['reviewVersion']=1
            r.fulfill(json=payloads[path]) if path in payloads else r.fulfill(status=404,json={})
        ctx.route('**/api/**',handler)
        page=ctx.new_page()
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(base+'/account?from='+theme,wait_until='domcontentloaded')
        cards=page.locator('.cab-booking')
        expect(cards).to_have_count(4,timeout=20000)
        expect(page.locator('.cabinet-page')).to_have_attribute('data-theme',theme)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
        # Upcoming sorted by real start, then unscheduled requests. No private
        # details outside of the details dialog.
        assert cards.first.locator('.cab-status').count()==1
        assert cards.first.locator('button').last.is_disabled()
        expect(cards.first.locator('.cab-booking-note')).to_be_visible()
        assert 'PRIVATE-REQUEST' not in page.locator('.cab-list').inner_text()
        screenshot=os.environ.get('CABINET_SCREENSHOT_DIR')
        if screenshot:
            Path(screenshot).mkdir(parents=True,exist_ok=True)
            page.screenshot(path=str(Path(screenshot)/f'{theme}-{width}-{lang}.png'),full_page=True)
        filters=page.locator('.cab-filter-group button')
        filters.nth(1).click();expect(cards).to_have_count(3)
        filters.nth(2).click();expect(cards).to_have_count(1)
        cards.first.locator('button').first.click()
        dialog=page.locator('.cab-dialog[open]')
        expect(dialog).to_contain_text('PRIVATE-LESSON')
        expect(dialog).to_contain_text('PRIVATE-LEARNER')
        assert dialog.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
        page.keyboard.press('Escape');expect(dialog).to_have_count(0)
        if lang=='en':
            # Real existing lesson transfer and original time protected until submission.
            cards.first.locator('button').nth(1).click()
            expect(dialog).to_be_visible()
            expect(dialog.locator('.cab-dialog-actions button').last).to_be_disabled()
            dialog.locator('.lesson-slots button').first.click()
            dialog.locator('.cab-dialog-actions button').last.click()
            expect(dialog).to_have_count(0)
            expect(cards).to_have_count(1)
            assert len(state['posts'])==1
            filters.first.click();expect(cards).to_have_count(4)
            cards.nth(1).locator('button').last.click()
            expect(dialog).to_be_visible()
            dialog.locator('.cab-dialog-actions button').first.click()
            expect(dialog).to_have_count(0);expect(cards).to_have_count(4)
            assert len(state['posts'])==1
            cards.nth(1).locator('button').last.click()
            dialog.locator('.cab-dialog-actions button').last.click()
            expect(cards).to_have_count(3)
            assert len(state['posts'])==2
            page.locator('.cab-nav button').nth(1).click()
            expect(cards).to_have_count(3)
            expect(cards.first.locator('.cab-date strong')).to_be_visible()
            review=cards.filter(has_text='Completed')
            review.get_by_role('button',name='Write a review').click()
            dialog.locator('.dc-rate-row button').nth(1).click()
            dialog.locator('input[value=anonymous]').check()
            dialog.locator('textarea').fill('Synthetic review')
            dialog.locator('.dc-review-consent input').check()
            dialog.locator('.cab-dialog-actions button').last.click()
            expect(cards.filter(has_text='Review under moderation')).to_have_count(1)
            page.locator('.cab-nav button').nth(3).click()
            checkbox=page.locator('.cab-toggle')
            checkbox.click()
            expect(checkbox).to_be_checked()
            assert state['subscribed']
            page.locator('.cab-nav button').nth(2).click()
            expect(page.locator('.cab-settings')).to_contain_text('test@example.invalid')
            # Navigation from cabinet opens the existing service form, not a second booking flow.
            page.locator('.cab-titlebar .cab-primary').click()
            dialog.locator('a[href="/it?book=1"]').click()
            expect(page.locator('.it-page dialog[open]')).to_be_visible(timeout=20000)
            page.keyboard.press('Escape')
            page.locator('.it-my-requests').click()
            expect(page.locator('.cab-sidebar')).to_be_visible(timeout=20000)
            page.locator('.cab-titlebar .cab-primary').click()
            dialog.locator('a[href="/lessons?book=1"]').click()
            expect(page.locator('.lessons-page dialog[open]')).to_be_visible(timeout=20000)
            page.keyboard.press('Escape')
            page.locator('.lesson-account-link').click()
            expect(page.locator('.cab-sidebar')).to_be_visible(timeout=20000)
            # A private details dialog already rendered in one tab must
            # disappear if another tab completes sign-out.
            cards.first.locator('button').first.click()
            expect(dialog).to_be_visible()
            second = ctx.new_page()
            second.goto(base+'/account?from='+theme,wait_until='domcontentloaded')
            expect(second.locator('.cab-sidebar')).to_be_visible(timeout=20000)
            second.locator('.cab-signout').click()
            second.locator('.cab-dialog-actions button').last.click()
            expect(second.locator('.dc-auth input[name=email]')).to_be_visible(timeout=20000)
            expect(page.locator('.dc-auth input[name=email]')).to_be_visible()
            expect(dialog).to_have_count(0)
            second.close()
            assert page.locator('.cab-booking').count()==0
            assert 'PRIVATE-' not in page.locator('body').inner_text()
            assert 'PRIVATE-' not in page.evaluate('JSON.stringify(localStorage)')
            assert len(state['posts'])==5,state['posts']
            # A read failure is not mistaken for an anonymous/empty account.
            state['fail_read']=True
            page.reload(wait_until='domcontentloaded')
            expect(page.locator('.cab-state [role=alert]')).to_be_visible()
            expect(page.locator('.dc-auth')).to_have_count(0)
            state['fail_read']=False
            page.locator('.cab-state button').click()
            expect(page.locator('.dc-auth')).to_be_visible()
        assert not errors,errors
        ctx.close()
        print('Cabinet:',theme,width,lang,flush=True)
    browser.close()
