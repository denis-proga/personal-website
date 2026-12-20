"""Public calendar and final appointment at midnight. Synthetic API only."""
import os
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
langs = ['ru','uk','en','es','de']

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),
        args=['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
    failures = []
    calls = []
    accepted = []
    unavailable = {'value': False}
    def open_page(width, lang):
        ctx = browser.new_context(viewport={'width':width,'height':900},reduced_motion='reduce')
        ctx.add_init_script(f"localStorage.setItem('i18nextLng','{lang}')")
        ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
        def api(r):
            path = urlparse(r.request.url).path
            query = parse_qs(urlparse(r.request.url).query)
            if path == '/api/it/':
                r.fulfill(json={'page':{'heading':'IT services','introduction':'Computer assistance','area':'Sabadell'},
                    'services':[{'id':1,'title':'Networking','audience':'both','skills':['Wi-Fi'],'examples':[]}],
                    'cases':[{'title':'Project','slug':'portfolio','description':''}], 'languages':langs,
                    'slots':[],'reviews':[],'csrf':'fakecsrf','requestVersion':2,'requestFormVersion':3,'bookingVersion':1,'scheduleVersion':1})
            elif path == '/api/it/mine/':
                r.fulfill(json={'email':'','items':[]})
            elif path == '/api/it/schedule/':
                offset=int(query['week'][0]); calls.append(offset)
                if unavailable['value']:
                    r.fulfill(status=400,json={});return
                first=monday+timedelta(weeks=offset)
                intervals=[[480,720],[915,1035]]
                days=[{'date':str(first+timedelta(days=i)),'busy':intervals+(
                    [[1380,1440]] if first+timedelta(days=i)!=tomorrow or accepted else []
                )} for i in range(7)]
                r.fulfill(json={'version':1,'week':offset,'weekStart':str(first),
                    'today':str(today),'now':now.astimezone(timezone.utc).isoformat(),
                    'opens':360,'closes':1440,'days':days})
            elif path == '/api/it/availability/':
                month=query['month'][0]
                r.fulfill(json={'days':{str(tomorrow):['22:45','23:00']} if str(tomorrow).startswith(month) else {},
                    'duration':60,'today':str(today),'opens':360,'closes':1440})
            elif path == '/api/it/request-v4/':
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
    expect(calendar.locator('.it-week-busy').first).to_have_attribute('aria-label','Недоступно, 08:00–12:00')
    track=calendar.locator('.it-week-track').first
    block=track.locator('.it-week-busy').nth(1)
    assert abs(float(block.evaluate("el=>parseFloat(el.style.top)"))-(915-360)/1080*100)<0.0001
    assert abs(float(block.evaluate("el=>parseFloat(el.style.height)"))-120/1080*100)<0.0001
    arrows=calendar.locator('.it-week-arrows button')
    expect(arrows.first).to_be_disabled()
    for i in range(1,5):
        arrows.last.click()
        expect(calendar.locator('.it-week-grid')).to_be_visible(timeout=10000)
        assert calls[-1]==i
    expect(arrows.last).to_be_disabled()
    unavailable['value']=True
    arrows.first.click()
    expect(calendar.locator('.it-week-grid')).to_have_count(0)
    expect(calendar.locator('.it-week-status button')).to_be_visible()
    unavailable['value']=False
    calendar.locator('.it-week-status button').click()
    expect(calendar.locator('.it-week-grid')).to_be_visible()
    ctx.close()
    print('weekly desktop: placement, 00:00, quarter-hour blocks, nav limit, error recovery',flush=True)

    for width,lang in [(320,'de'),(390,'uk'),(390,'es'),(768,'en')]:
        ctx,page,calendar=open_page(width,lang)
        expect(calendar.locator('.it-week-day:visible')).to_have_count(1)
        expect(calendar.locator('.it-week-day-picker button')).to_have_count(7)
        calendar.locator('.it-week-day-picker button').last.click()
        expect(calendar.locator('.it-week-day.is-mobile-day .it-week-day-head strong')).to_have_text(str((monday+timedelta(days=6)).day))
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
        assert calendar.evaluate('el=>el.scrollWidth <= el.clientWidth+1')
        ctx.close()
        print('weekly responsive',width,lang,flush=True)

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
    form.locator('.it-days button:enabled').first.click()
    form.locator('.it-time-wheel').first.focus()
    page.keyboard.press('End')
    expect(form.locator('.it-calendar-panel')).to_contain_text('Working hours: 06:00–00:00')
    expect(form.locator('.it-reservation-range')).to_have_text('Planned time: 23:00–00:00 (next day)')
    expect(form.locator('.it-reservation-note')).to_contain_text('not a price calculation')
    form.locator('.it-calendar-done').click()
    count=len(calls)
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
