"""Public review cards, filters and aligned footers. Local synthetic API only."""
import os
from urllib.parse import urlparse, parse_qs
from pathlib import Path
from datetime import date, timedelta
from playwright.sync_api import sync_playwright, expect

base=os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1','localhost')
ratings=[5,5,2,4,5,1]
texts=['Fast, clear help.', 'Really helpful 🙂. With clear explanations and practical next steps. Thank you!\n\n' + ('A very detailed paragraph explaining everything.\n' * 25),
       'I would have liked a clearer plan after the meeting.', 'Good work.', 'Excellent.', 'Not resolved.']
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),
        args=['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
    for kind,width,lang in [('it',1440,'ru'),('lessons',1440,'en'),('it',390,'uk'),('lessons',320,'de'),('it',768,'es')]:
        ctx=browser.new_context(viewport={'width':width,'height':920},reduced_motion='reduce')
        ctx.add_init_script(f"localStorage.setItem('i18nextLng','{lang}')")
        ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
        entries=[dict(id=i+1,rating=rating,text=texts[i],name='Test Client' if i!=2 else '',
                      date=f'2026-12-{18-i:02d}T12:00:00Z',format=('remote' if i%2 else 'advice') if kind=='it' else ('en' if i%2 else 'es'))
                 for i,rating in enumerate(ratings)]
        calls=[]
        posted=[]
        state={'signed_in':width==1440,'public_empty':False,'completed':False}
        def handler(r):
            path=urlparse(r.request.url).path
            if path==f'/api/{kind}/login/':
                assert parse_qs(r.request.post_data or '')['email']==['test@example.test']
                r.fulfill(json={'ok':True,'retryAfter':60,'expiresIn':600});return
            if path==f'/api/{kind}/verify/':
                assert parse_qs(r.request.post_data or '')['code']==['123456']
                state['signed_in']=True
                r.fulfill(json={'ok':True,'csrf':'token'});return
            if path=='/api/it/schedule/':
                first=date(2026,12,21)
                r.fulfill(json=dict(version=1,week=0,weekStart=str(first),today='2026-12-23',
                    now='2026-12-23T12:00:00Z',opens=360,closes=1440,
                    days=[dict(date=str(first+timedelta(days=i)),busy=[],starts=[]) for i in range(7)]));return
            if path==f'/api/{kind}/reviews/submit/1/':
                assert r.request.method=='POST'
                assert r.request.headers.get('x-csrftoken')=='token'
                fields=parse_qs(r.request.post_data or '')
                assert fields['rating']==['2'] and fields['displayMode']==['anonymous'] and fields['consent']==['true']
                assert fields['text']==['A constructive criticism.']
                assert not posted
                posted.append(fields)
                r.fulfill(status=201,json={'ok':True,'state':'pending'});return
            if path==f'/api/{kind}/cabinet/':
                item=dict(id='1',kind='it' if kind=='it' else 'lesson',status='done' if state['completed'] else 'past',group='history',
                    start='2026-12-18T10:00:00Z',end='2026-12-18T11:00:00Z',duration=60,created='2026-12-16T10:00:00Z',
                    canCancel=False,canMove=False,canReview=state['completed'] and not posted,reviewNeedsCompletion=not state['completed'],review='pending' if posted else '',
                    mode='remote',name='Test Client',consultationMode='',serviceTitle='Support',source='en',target='es',learner='Learner')
                other=dict(item,id='2',kind='lesson' if kind=='it' else 'it',canReview=True,review='')
                # Review navigation defaults to the relevant service; the other
                # service remains accessible through the existing shared filters.
                r.fulfill(json=dict(scope=kind,email='test@example.test' if state['signed_in'] else '',
                    name='Test Client' if state['signed_in'] else '',csrf='token',subscribed=False,
                    now='2026-12-23T12:00:00Z',items=[item] if state['signed_in'] else [],reviewVersion=1));return
            if path==f'/api/{kind}/reviews/':
                q=parse_qs(urlparse(r.request.url).query)
                calls.append(q)
                if state['public_empty']:
                    r.fulfill(json=dict(version=1,total=0,count=0,average=None,distribution={str(n):0 for n in range(1,6)},page=1,pages=1,items=[]));return
                rows=entries[:]
                if q.get('rating'): rows=[x for x in rows if x['rating']==int(q['rating'][0])]
                if q.get('format'): rows=[x for x in rows if x['format']==q['format'][0]]
                sort=q.get('sort',['recent'])[0]
                if sort!='recent': rows.sort(key=lambda x:x['rating'],reverse=sort=='high')
                page=int(q.get('page',['1'])[0])
                r.fulfill(json=dict(version=1,total=len(entries),count=len(rows),average=sum(ratings)/len(ratings),
                    distribution={str(n):ratings.count(n) for n in range(1,6)},page=page,pages=max(1,(len(rows)+3)//4),
                    items=rows[(page-1)*4:page*4]));return
            payloads={
                '/api/it/':dict(page=dict(heading='IT services',introduction='Help with computers',area='Barcelona'),
                    services=[dict(id=1,title='Support',audience='both',skills=['Wi-Fi'],examples=[])],
                    cases=[dict(title='Portfolio',slug='portfolio',description='')],languages=['en'],reviews=[],slots=[],csrf='token',
                    requestVersion=2,requestFormVersion=3,bookingVersion=1,reviewVersion=1,scheduleVersion=1),
                '/api/it/mine/':dict(email='',items=[]),
                '/api/lessons/':dict(directions=[dict(id=1,source=lang,target='es',intro='Language lesson',exercises=[])],
                    slots=[],reviews=[],reviewVersion=1),
                '/api/lessons/session/':dict(email='',csrf='token',bookings=[]),
            }
            r.fulfill(json=payloads[path]) if path in payloads else r.fulfill(status=404,json={})
        ctx.route('**/api/**',handler)
        page=ctx.new_page()
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(base+'/'+kind,wait_until='domcontentloaded')
        section=page.locator('.dc-public-reviews')
        cards=section.locator(':scope > .dc-reviews-grid .dc-review-card')
        expect(cards).to_have_count(3,timeout=20000)
        section.scroll_into_view_if_needed()
        if kind=='it':
            expect(page.locator('.it-week-grid')).to_be_visible(timeout=15000)
            assert page.evaluate('''() => {
                const calendar=document.querySelector('.it-week-section');
                const reviews=document.querySelector('.dc-public-reviews');
                const works=document.querySelector('.it-cases').closest('section');
                return calendar.nextElementSibling===reviews && reviews.nextElementSibling===works;
            }'''), 'IT section order'
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
        if width==1440:
            heights=[c.bounding_box()['height'] for c in cards.all()]
            assert max(heights)-min(heights)<=1,heights
            ys=[c.locator('.dc-review-foot').bounding_box()['y'] for c in cards.all()]
            assert max(ys)-min(ys)<=1,ys
        screenshot=os.environ.get('PORTFOLIO_REVIEW_SCREENSHOTS')
        # Entire card opens a scrollable, full-text native dialog, including emoji and paragraph breaks.
        cards.nth(1).locator('.dc-review-hit').click()
        detail=section.locator('.dc-review-detail-dialog[open]')
        expect(detail).to_be_visible()
        assert detail.locator('.dc-review-detail-text').text_content()==texts[1]
        assert detail.locator('.dc-review-detail-text').evaluate('(e)=>e.scrollHeight>e.clientHeight')
        assert detail.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
        page.keyboard.press('Escape')
        expect(detail).to_have_count(0)
        expect(cards.nth(1).locator('.dc-review-hit')).to_be_focused()
        if screenshot:
            Path(screenshot).mkdir(parents=True,exist_ok=True)
            section.screenshot(path=str(Path(screenshot)/f'public-{kind}-{width}.png'))
        section.locator('.dc-reviews-bottom button').click()
        dialog=section.locator('.dc-reviews-dialog[open]')
        expect(dialog.locator('.dc-review-card')).to_have_count(4)
        assert dialog.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
        if screenshot: page.screenshot(path=str(Path(screenshot)/f'all-{kind}-{width}.png'))
        dialog.locator('.dc-reviews-pagination button').last.click()
        expect(dialog.locator('.dc-review-card')).to_have_count(2)
        dialog.locator('.dc-reviews-pagination button').first.click()
        expect(dialog.locator('.dc-review-card')).to_have_count(4)
        filters=dialog.locator('.dc-reviews-filters select')
        filters.nth(0).select_option('2')
        expect(dialog.locator('.dc-review-card')).to_have_count(1)
        expect(dialog.locator('.dc-review-card')).to_contain_text(texts[2])
        filters.nth(0).select_option('')
        filters.nth(2).select_option('low')
        expect(dialog.locator('.dc-review-card').first).to_contain_text(texts[-1])
        filters.nth(1).select_option('remote' if kind=='it' else 'en')
        expect(dialog.locator('.dc-review-card')).to_have_count(3)
        origin=dialog.locator('.dc-review-card').first.locator('.dc-review-hit')
        origin.click()
        expect(detail).to_be_visible()
        page.keyboard.press('Escape')
        expect(detail).to_have_count(0)
        expect(dialog).to_be_visible()
        expect(filters.nth(1)).to_have_value('remote' if kind=='it' else 'en')
        expect(filters.nth(2)).to_have_value('low')
        expect(origin).to_be_focused()
        page.keyboard.press('Escape')
        expect(dialog).to_have_count(0)
        # The public link must remain available when there are no published reviews.
        if width==390:
            state['public_empty']=True
            page.reload(wait_until='domcontentloaded')
            expect(section.locator('.dc-reviews-empty')).to_be_visible(timeout=20000)
            expect(section.locator('.dc-reviews-bottom button')).to_be_disabled()
        link=section.locator('.dc-reviews-bottom a')
        expect(link).to_be_visible()
        link.click()
        if not state['signed_in']:
            auth=page.locator('.cab-login .dc-auth')
            auth.locator('input[name=email]').fill('test@example.test',timeout=20000)
            auth.locator('.dc-auth-primary').click()
            digits=auth.locator('.dc-auth-digits input')
            expect(digits).to_have_count(6)
            for i,n in enumerate('123456'): digits.nth(i).fill(n)
            auth.locator('.dc-auth-primary').click()
        expect(page.locator('.cab-nav button').nth(1)).to_have_attribute('aria-current','page',timeout=20000)
        expect(page.locator('.cab-filter-group')).to_have_count(0)
        assert '/'+kind+'/account' in page.url
        booking=page.locator('.cab-booking')
        expect(booking).to_have_count(1)
        expect(booking.locator('.cab-review-panel')).to_be_visible()
        expect(booking.locator('.cab-review-panel button')).to_have_count(0)
        state['completed']=True
        page.locator('.cab-refresh').click()
        expect(booking.locator('.cab-review-panel button')).to_be_visible()
        page.locator('.cab-nav button').nth(0).click()
        expect(page.locator('.cab-review-banner')).to_be_visible()
        page.locator('.cab-review-banner button').click()
        expect(booking.locator('.cab-review-panel button')).to_be_visible()
        if width==1440:
            booking.locator('.cab-booking-actions button').click()
            page.locator('.cab-dialog[open] .cab-review-panel button').click()
        else:
            booking.locator('.cab-review-panel button').click()
        form=page.locator('.cab-dialog[open] .dc-review-form')
        expect(form).to_be_visible()
        submit=form.locator('.dc-review-submit button').last
        expect(submit).to_be_disabled()
        picker=form.locator('.dc-star-picker');box=picker.bounding_box()
        assert picker.get_attribute('aria-valuenow') is None
        picker.click(position={'x':box['width']*.88,'y':box['height']/2})
        assert picker.get_attribute('aria-valuenow')=='4.5'
        picker.press('ArrowLeft');assert picker.get_attribute('aria-valuenow')=='4'
        picker.press('Home');assert picker.get_attribute('aria-valuenow')=='1'
        picker.press('ArrowLeft');assert picker.get_attribute('aria-valuenow')=='1'
        picker.click(position={'x':box['width']*.38,'y':box['height']/2})
        assert picker.get_attribute('aria-valuenow')=='2'
        form.locator('input[value=anonymous]').check()
        form.locator('textarea').fill('A constructive criticism.')
        expect(submit).to_be_disabled()
        form.locator('.dc-review-consent input').check()
        expect(submit).to_be_enabled()
        assert page.locator('.cab-dialog[open]').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
        if screenshot: page.screenshot(path=str(Path(screenshot)/f'write-{kind}-{width}.png'))
        submit.click()
        expect(page.locator('.cab-dialog[open]')).to_have_count(0)
        expect(booking.locator('.cab-review-status')).to_be_visible()
        expect(booking.locator('.cab-booking-actions button')).to_have_count(1)
        assert len(posted)==1
        assert calls and not errors,errors
        print(f'{kind} {width}px {lang}: reviews, filters, pagination, stable cards',flush=True)
        ctx.close()
    browser.close()
