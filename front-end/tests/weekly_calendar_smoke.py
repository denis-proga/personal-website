"""Public calendar and final appointment at midnight. Synthetic API only."""
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright, expect

base = os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1','localhost')
madrid = ZoneInfo('Europe/Madrid')
# Use an actual current Barcelona week so the booking form and public
# calendar agree independently of runner time zone or month/year boundaries.
today = datetime.now(madrid).date()
now = datetime.combine(today, datetime.min.time(), tzinfo=madrid) + timedelta(hours=14, minutes=30)
monday = today - timedelta(days=today.weekday())
tomorrow = today + timedelta(days=1)
booking_day = monday + timedelta(days=7)
langs = ['ru','uk','en','es','de']

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),
        args=['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
    failures = []
    calls = []
    accepted = []
    verified = {'email':''}
    auth_calls = []
    deny_once = {'value':False}
    unavailable = {'value': False}
    def open_page(width, lang, motion='reduce'):
        ctx = browser.new_context(viewport={'width':width,'height':900},reduced_motion=motion,has_touch=width<600)
        ctx.add_init_script(f"localStorage.setItem('i18nextLng','{lang}')")
        ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
        def api(r):
            path = urlparse(r.request.url).path
            query = parse_qs(urlparse(r.request.url).query)
            if path == '/api/it/':
                r.fulfill(json={'page':{'heading':'IT services','introduction':'Computer assistance','area':'Sabadell'},
                    'services':[{'id':1,'title':'Networking','audience':'both','skills':['Wi-Fi'],'examples':[]}],
                    'cases':[{'title':'Project','slug':'portfolio','description':''}], 'languages':langs,
                    'slots':[],'reviews':[],'csrf':'fakecsrf','requestVersion':2,'requestFormVersion':3,'bookingVersion':1,'bookingProtectionVersion':1,'scheduleVersion':1})
            elif path == '/api/it/mine/':
                r.fulfill(json={'email':verified['email'],'items':[]})
            elif path == '/api/it/schedule/':
                offset=int(query['week'][0]); calls.append(offset)
                if unavailable['value']:
                    r.fulfill(status=400,json={});return
                first=monday+timedelta(weeks=offset)
                intervals=[[480,600],[600,720],[915,1035]]
                days=[]
                for i in range(7):
                    d=first+timedelta(days=i)
                    busy=intervals+([[1380,1440]] if d!=tomorrow or accepted else [])
                    starts=[minute for minute in range(360,1381,30)
                        if datetime.combine(d,datetime.min.time(),tzinfo=madrid)+timedelta(minutes=minute)>=now+timedelta(hours=3)
                        and not any(minute<end and minute+60>start for start,end in busy)]
                    days.append({'date':str(d),'busy':busy,'starts':starts})
                r.fulfill(json={'version':1,'week':offset,'weekStart':str(first),
                    'today':str(today),'now':now.astimezone(timezone.utc).isoformat(),
                    'opens':360,'closes':1440,'days':days})
            elif path == '/api/it/availability/':
                month=query['month'][0]
                mode=query['mode'][0]
                method=query.get('consultation_mode',[''])[0]
                starts=['14:00','18:00'] if mode=='advice' and method=='online' else ['18:00','18:30'] if mode=='remote' else ['19:00']
                available={str(booking_day):starts}
                if mode=='advice' and method=='online':
                    available[str(tomorrow)]=['22:45','23:00'] if tomorrow!=booking_day else ['14:00','18:00','22:45','23:00']
                r.fulfill(json={'days':{d:times for d,times in available.items() if d.startswith(month)},
                    'duration':60 if mode=='advice' else 120,'today':str(today),'opens':360,'closes':1440})
            elif path == '/api/it/login/':
                auth_calls.append(path)
                assert parse_qs(r.request.post_data or '')['email']==['calendar@example.invalid']
                r.fulfill(json={'ok':True,'retryAfter':60,'expiresIn':600})
            elif path == '/api/it/verify/':
                auth_calls.append(path)
                assert parse_qs(r.request.post_data or '')['code']==['123456']
                verified['email']='calendar@example.invalid'
                r.fulfill(json={'ok':True,'csrf':'new-csrf'})
            elif path == '/api/it/request-v4/':
                assert verified['email']=='calendar@example.invalid'
                if deny_once['value']:
                    deny_once['value']=False
                    r.fulfill(status=429,json={'ok':False,'code':'bookingDaily'})
                    return
                accepted.append(parse_qs(r.request.post_data or ''))
                r.fulfill(status=201,json={'reference':'12345678-0000-0000-0000-000000000000'})
            else:
                r.fulfill(status=404,json={})
        ctx.route('**/api/**',api)
        page=ctx.new_page()
        page.on('pageerror',lambda err:failures.append(str(err)))
        page.goto(base+'/it',wait_until='domcontentloaded')
        calendar=page.locator('.it-week-section')
        expect(calendar.locator('.it-week-grid')).to_be_visible(timeout=20000)
        return ctx,page,calendar

    ctx,page,calendar=open_page(1440,'ru')
    # Calendar must occur between process and example work sections.
    assert calendar.evaluate("el=>el.previousElementSibling.querySelector('.it-process')!==null && el.nextElementSibling.querySelector('.it-cases')!==null")
    expect(calendar.locator('.it-week-day:visible')).to_have_count(7)
    expect(calendar.locator('.it-week-axis-times span').last).to_have_text('00:00')
    expect(calendar.locator('.it-week-now')).to_be_visible()
    expect(calendar.locator('.it-week-now')).to_have_text('14:30')
    expect(calendar.locator('.it-week-busy').first).to_have_attribute('aria-label','Недоступно, 08:00–10:00')
    track=calendar.locator('.it-week-track').first
    expect(track.locator('.it-week-busy.touches-after')).to_have_count(1)
    expect(track.locator('.it-week-busy.touches-before')).to_have_count(1)
    assert track.locator('.it-week-busy').nth(0).evaluate('(el)=>Math.abs(el.getBoundingClientRect().bottom-el.nextElementSibling.getBoundingClientRect().top)<1')
    block=track.locator('.it-week-busy').nth(2)
    assert abs(float(block.evaluate("el=>parseFloat(el.style.top)"))-(915-360)/1080*100)<0.0001
    assert abs(float(block.evaluate("el=>parseFloat(el.style.height)"))-120/1080*100)<0.0001
    # Every empty past/too-soon cell explains why it cannot open a form.
    past=calendar.locator(f'.it-week-info[data-date="{today}"][data-start="06:00"]')
    past.hover()
    expect(page.locator('.it-week-tip')).to_have_text('Это время уже прошло')
    assert page.locator('.it-week-tip').evaluate("e=>getComputedStyle(e).borderRadius")=='9px'
    assert page.locator('.it-week-tip').evaluate("e=>getComputedStyle(e).backgroundColor")=='rgb(255, 255, 255)'
    past.click()
    expect(page.locator('dialog[open]')).to_have_count(0)
    # 14:30 is current time; 15:00 is less than three hours away.
    soon=calendar.locator(f'.it-week-info[data-date="{today}"][data-start="15:00"]')
    soon.hover()
    expect(page.locator('.it-week-tip')).to_have_text('Запись минимум за 3 часа')
    busy=calendar.locator(f'.it-week-busy[aria-label="Недоступно, 08:00–10:00"]').first
    busy.hover()
    expect(busy).to_have_class(re.compile(r'is-inspected'))
    expect(page.locator('.it-week-tip')).to_have_text('Недоступно · 08:00–10:00')
    expect(calendar.locator('.it-week-info.is-inspected')).to_have_count(0)
    assert busy.evaluate("e=>e.parentElement.querySelector('[data-start=\"09:00\"]')===null")
    busy.click()
    expect(page.locator('dialog[open]')).to_have_count(0)
    arrows=calendar.locator('.it-week-arrows button')
    expect(arrows.first).to_be_disabled()
    for i in range(1,5):
        arrows.last.click()
        expect(calendar.locator('.it-week-slide-current')).to_have_attribute('data-week',str(i),timeout=10000)
        expect(calendar.locator('.it-week-stage')).to_have_attribute('aria-busy','false')
        assert calls[-1]==i
    expect(arrows.last).to_be_disabled()
    unavailable['value']=True
    arrows.first.click()
    expect(calendar.locator('.it-week-slide-current')).to_have_attribute('data-week','4')
    expect(calendar.locator('.it-week-inline-status button')).to_be_visible()
    expect(calendar.locator('.it-week-slot')).to_have_count(0)
    unavailable['value']=False
    calendar.locator('.it-week-inline-status button').click()
    expect(calendar.locator('.it-week-slide-current')).to_have_attribute('data-week','3')
    ctx.close()
    print('weekly desktop: placement, 00:00, quarter-hour blocks, nav limit, error recovery',flush=True)

    for width,lang in [(320,'de'),(390,'uk'),(390,'es'),(768,'en')]:
        ctx,page,calendar=open_page(width,lang)
        expect(calendar.locator('.it-week-day:visible')).to_have_count(1)
        if width<600:
            past=calendar.locator('.it-week-day.is-mobile-day .it-week-info[data-start="06:00"]')
            past.tap()
            expect(page.locator('.it-week-tip')).to_be_visible()
            expect(page.locator('dialog[open]')).to_have_count(0)
        expect(calendar.locator('.it-week-day-picker button')).to_have_count(7)
        calendar.locator('.it-week-day-picker button').last.click()
        expect(calendar.locator('.it-week-day.is-mobile-day .it-week-day-head strong')).to_have_text(str((monday+timedelta(days=6)).day))
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
        assert calendar.evaluate('el=>el.scrollWidth <= el.clientWidth+1')
        ctx.close()
        print('weekly responsive',width,lang,flush=True)

    # Real directional animation, with both weeks simultaneously mounted;
    # then select a start that works for an hour but not a two-hour appointment.
    ctx,page,calendar=open_page(1440,'en','no-preference')
    arrows=calendar.locator('.it-week-arrows button')
    # Record the animation start rather than sampling a 400 ms window from Python.
    page.evaluate('''() => {
      window.weekAnimations = [];
      const record = e => {
        if(e.target.matches('.it-week-slide-current')) {
          const stage=e.target.parentElement;
          window.weekAnimations.push([e.animationName,!!stage.querySelector('.it-week-slide-outgoing')]);
        }
      };
      document.querySelector('.it-week-section').addEventListener('animationstart',record);
    }''')
    arrows.last.click()
    expect(calendar.locator('.it-week-slide-current')).to_have_attribute('data-week','1')
    expect(calendar.locator('.it-week-slide-outgoing')).to_have_count(0)
    arrows.first.click()
    expect(calendar.locator('.it-week-slide-current')).to_have_attribute('data-week','0')
    expect(calendar.locator('.it-week-slide-outgoing')).to_have_count(0)
    assert page.evaluate('window.weekAnimations') == [['it-week-enter-next',True],['it-week-enter-previous',True]]
    arrows.last.click()
    expect(calendar.locator('.it-week-slide-current')).to_have_attribute('data-week','1')
    expect(calendar.locator('.it-week-slide-outgoing')).to_have_count(0)
    slot=calendar.locator(f'.it-week-slot[data-date="{booking_day}"][data-start="14:00"]')
    expect(slot).to_have_count(1)
    expect(calendar.locator(f'.it-week-slot[data-date="{booking_day}"][data-start="14:30"]')).to_have_count(0)
    slot.hover()
    expect(slot.locator('span')).to_have_text('14:00–15:00')
    slot.click()
    form=page.locator('dialog[open] form').first
    expect(form.locator('input[name=preferred]')).to_have_value(f'{booking_day} 14:00')
    expect(form.locator('select[name=service]')).to_have_value('')
    form.locator('select[name=service]').select_option('1')
    form.locator('textarea[name=details]').fill('Preserve this draft')
    form.locator('input[name=name]').fill('Test')
    form.locator('input[name=email]').fill('calendar@example.invalid')
    expect(form.locator('button.it-primary')).to_be_enabled()
    form.locator('select[name=mode]').select_option('remote')
    expect(form.locator('.it-time-conflict [role=alert]')).to_be_visible()
    expect(form.locator('button.it-primary')).to_be_disabled()
    expect(form.locator('input[name=preferred]')).to_have_value(f'{booking_day} 14:00')
    expect(form.locator('textarea[name=details]')).to_have_value('Preserve this draft')
    form.locator('.it-time-alternatives button').first.click()
    expect(form.locator('input[name=preferred]')).to_have_value(f'{booking_day} 18:00')
    expect(form.locator('button.it-primary')).to_be_enabled()
    expect(form.locator('textarea[name=details]')).to_have_value('Preserve this draft')
    form.locator('select[name=mode]').select_option('visit')
    expect(form.locator('.it-time-conflict [role=alert]')).to_be_visible()
    expect(form.locator('button.it-primary')).to_be_disabled()
    assert not accepted
    ctx.close()
    print('directional week transition, one-hour selection, recheck, suggestions, preserved draft',flush=True)

    ctx,page,calendar=open_page(390,'en')
    page.locator('.it-hero .it-primary').click()
    form=page.locator('dialog[open] form').first
    form.locator('select[name=service]').select_option('1')
    form.locator('textarea[name=details]').fill('Synthetic request')
    form.locator('input[name=name]').fill('Test')
    form.locator('input[name=email]').fill('calendar@example.invalid')
    form.locator('.it-date-toggle').click()
    if tomorrow.month!=today.month:
        form.locator('.it-month-bar button').last.click()
    form.locator('.it-days button:enabled').filter(has_text=re.compile(r'^'+str(tomorrow.day)+r'$')).click()
    form.locator('.it-time-wheel').first.focus()
    page.keyboard.press('End')
    expect(form.locator('.it-calendar-panel')).to_contain_text('Working hours: 06:00–00:00')
    expect(form.locator('.it-reservation-range')).to_have_text('Planned time: 23:00–00:00 (next day)')
    expect(form.locator('.it-reservation-note')).to_contain_text('not a price calculation')
    form.locator('.it-calendar-done').click()
    count=len(calls)
    form.locator('button.it-primary').click()
    auth=page.locator('form.dc-auth')
    expect(auth).to_be_visible()
    expect(auth.locator('input[name=email]')).to_have_value('calendar@example.invalid')
    expect(auth.locator('input[name=email]')).to_be_disabled()
    assert not accepted and not auth_calls
    auth.locator('.dc-auth-primary').click()
    digits=auth.locator('.dc-auth-digits input')
    expect(digits).to_have_count(6)
    for i,digit in enumerate('123456'):
        digits.nth(i).fill(digit)
    auth.locator('.dc-auth-primary').click()
    expect(auth).to_have_count(0)
    expect(form).to_be_visible()
    expect(form.locator('textarea[name=details]')).to_have_value('Synthetic request')
    expect(form.locator('input[name=name]')).to_have_value('Test')
    expect(form.locator('input[name=preferred]')).to_have_value(str(tomorrow)+' 23:00')
    expect(form.locator('input.dc-locked-value[type=email]')).to_be_disabled()
    expect(form.locator('input[name=email]')).to_have_value('calendar@example.invalid')
    assert not accepted and len(auth_calls)==2
    deny_once['value']=True
    form.locator('button.it-primary').click()
    expect(page.locator('.it-form-alert')).to_contain_text('daily request limit')
    expect(form.locator('textarea[name=details]')).to_have_value('Synthetic request')
    assert not accepted
    form.locator('button.it-primary').click()
    expect(page.locator('.it-ref')).to_be_visible()
    assert accepted[-1]['preferred']==[str(tomorrow)+' 23:00']
    page.wait_for_function("document.querySelector('.it-week-grid')")
    # Booking invalidates the displayed public data without a reload.
    import time
    until = time.monotonic()+10
    while len(calls)<=count and time.monotonic()<until:
        page.wait_for_timeout(50)
    assert len(calls)>count
    ctx.close()
    browser.close()
    assert not failures,failures
    print('midnight booking and calendar refresh passed',flush=True)
