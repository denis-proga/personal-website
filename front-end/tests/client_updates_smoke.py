"""Private unread badges, scoped read acknowledgements and retry, synthetic API."""
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright, expect

base=os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1','localhost')
now=datetime(2030,1,7,9,tzinfo=timezone.utc)
def date(days=0,hour=0):
    return (now+timedelta(days=days,hours=hour)).isoformat()

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),
        args=['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
    for scope,width,lang in [('it',1440,'ru'),('it',390,'es'),('lessons',320,'de')]:
        ctx=browser.new_context(viewport={'width':width,'height':900},reduced_motion='reduce')
        ctx.add_init_script(f"localStorage.setItem('i18nextLng','{lang}')")
        ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
        kind='it' if scope=='it' else 'lesson'
        items=[dict(kind=kind,id='111',status='confirmed',group='upcoming',
            start=date(2),end=date(2,1),duration=60,created=date(-2),
            canCancel=True,canMove=True,canReview=False,review='',serviceTitle='Test IT',
            mode='advice',consultationMode='online',source='en',target='es',learner='Client',
            unread=dict(count=2,through=12,events=['duration','reply'] if scope=='it' else ['duration','details'])),
            dict(kind=kind,id='222',status='done',group='history',
            start=date(-2),end=date(-2,1),duration=60,created=date(-3),
            canCancel=False,canMove=False,canReview=False,review='',serviceTitle='Old appointment',
            mode='advice',consultationMode='online',source='en',target='es',learner='Client',
            unread=dict(count=1,through=10,events=['done']))]
        sections={'profile':dict(count=1,through=13,events=['profileReset'])}
        errors=[]; posts=[]; signed={'value':True}; fail={'value':True}
        def handler(r):
            path=urlparse(r.request.url).path
            owner=path.split('/')[2]
            email=owner+'@example.invalid' if signed['value'] else ''
            active=owner==scope and signed['value']
            total=(sum(i.get('unread',{}).get('count',0) for i in items)+sum(v['count'] for v in sections.values())) if active else 0
            if path==f'/api/{owner}/cabinet/':
                data=dict(scope=owner,csrf='token-'+owner,email=email,name='Client' if email else '',
                    now=now.isoformat(),items=items if active else [],profile=None,subscribed=False,reviewVersion=1)
                if email:
                    data.update(updatesVersion=1,sectionUpdates=sections if active else {},
                        notificationVersion=1,notifications=dict(reminder=True,review=False,important=True,reply=False,reminderHours=24,remindersEnabled=True,enabled=True))
                r.fulfill(json=data);return
            if path==f'/api/{owner}/updates/read/':
                fields={k:v[0] for k,v in parse_qs(r.request.post_data or '',keep_blank_values=True).items()}
                assert active and r.request.headers.get('x-csrftoken')=='token-'+owner
                posts.append(fields)
                if fail['value']:
                    r.fulfill(status=503,json={});return
                if fields['section']=='appointment':
                    i=next(i for i in items if i['id']==fields['item'])
                    assert int(fields['through'])==i['unread']['through']
                    i.pop('unread')
                else:
                    assert fields=={'section':'profile','item':'','through':'13'}
                    sections.pop('profile')
                r.fulfill(json={'ok':True});return
            payloads={'/api/it/':dict(services=[],cases=[],slots=[],reviews=[],languages=['en'],page=None,csrf='token-it',requestVersion=2,requestFormVersion=3,bookingVersion=1),
                '/api/lessons/':dict(directions=[],slots=[],reviews=[]),
                '/api/it/mine/':dict(email=email,items=[],unreadCount=total),
                '/api/lessons/session/':dict(email=email,csrf='token-lessons',bookings=[],unreadCount=total)}
            r.fulfill(json=payloads[path]) if path in payloads else r.fulfill(status=404,json={})
        ctx.route('**/api/**',handler)
        page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
        link='.it-my-requests' if scope=='it' else '.lesson-account-link'
        page.goto(base+'/'+scope,wait_until='domcontentloaded')
        expect(page.locator(link+' .dc-unread-count')).to_have_text('4',timeout=20000)
        page.locator(link).click()
        total=page.locator('.cab-titlebar .dc-unread-count')
        expect(total).to_have_text('4',timeout=20000)
        nav=page.locator('.cab-nav button')
        expect(nav.nth(0).locator('.dc-unread-count')).to_have_text('2')
        expect(nav.nth(1).locator('.dc-unread-count')).to_have_text('1')
        expect(nav.nth(2).locator('.dc-unread-count')).to_have_text('1')
        card=page.locator('.cab-booking').first
        expect(card.locator('.dc-unread-count')).to_have_text('2')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        card.locator('button').first.click()
        expect(page.locator('.cab-dialog[open]')).to_be_visible()
        expect(total).to_have_text('4')
        page.keyboard.press('Escape')
        expect(page.locator('.cab-dialog[open]')).to_have_count(0)
        fail['value']=False
        card.locator('button').first.click()
        expect(total).to_have_text('2')
        expect(card.locator('.dc-unread-count')).to_have_count(0)
        page.keyboard.press('Escape')
        expect(page.locator('.cab-dialog[open]')).to_have_count(0)
        nav.nth(2).click()
        expect(page.locator('.cab-section-update')).to_be_visible()
        page.locator('.cab-section-update button').click()
        expect(total).to_have_text('1')
        nav.nth(1).click()
        expect(page.locator('.cab-booking .dc-unread-count')).to_have_text('1')
        page.reload(wait_until='domcontentloaded')
        expect(total).to_have_text('1',timeout=20000)
        assert len(posts)==3,posts
        other='lessons' if scope=='it' else 'it'
        page.goto(base+'/'+other+'/account',wait_until='domcontentloaded')
        expect(page.locator('.cab-person')).to_be_visible(timeout=20000)
        expect(total).to_have_count(0)
        signed['value']=False
        page.goto(base+'/'+scope,wait_until='domcontentloaded')
        expect(page.locator(link)).to_be_visible()
        expect(page.locator(link+' .dc-unread-count')).to_have_count(0)
        assert not errors,errors
        ctx.close()
        print('Unread badges:',scope,width,lang,flush=True)
    browser.close()
    print('PASS: private scoped counts, failed acknowledgement, successful read, reload, logout and responsive UI')
