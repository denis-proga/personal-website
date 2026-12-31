"""Booking a lesson: online and at home, for oneself, a child and a family.
Only loopback resources and synthetic API responses, never production writes.
"""
import json
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright, expect

base=os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1','localhost')
now=datetime.now(ZoneInfo('Europe/Madrid'))
monday=now.date()-timedelta(days=now.weekday())
day=monday+timedelta(days=9)  # Wednesday of the next week
STARTS=['10:15','10:30','10:45','11:00','17:00','17:15','17:30']

def local(date,clock):return datetime.fromisoformat(f'{date}T{clock}').replace(tzinfo=ZoneInfo('Europe/Madrid')).isoformat()

def week(offset):
    first=monday+timedelta(weeks=offset);days=[first+timedelta(days=i) for i in range(7)]
    return dict(version=1,week=offset,weekStart=str(first),today=str(now.date()),now=now.astimezone(timezone.utc).isoformat(),opens=360,closes=1440,
        days=[dict(date=str(d),busy=[[480,600]],starts=list(range(600,1381,30)) if d>now.date() else []) for d in days])

class Server:
    def __init__(self,email='',**catalog):
        self.email,self.saved,self.replies,self.asked,self.posts=email,{},[],[],[]
        self.trusted,self.series=True,[]
        self.catalog=dict(directions=[dict(id=1,source='en',target='es',intro='',exercises=[])],slots=[],reviews=[],
            lessonBookingVersion=1,reviewVersion=1,locationSearchVersion=0,closedPairs=[],bookingPaused=False,**catalog)
    def handle(self,route):
        request=route.request;url=urlparse(request.url);path=url.path
        if url.hostname not in ('127.0.0.1','localhost'):return route.abort()
        if not path.startswith('/api/'):return route.continue_()
        if request.method=='POST':
            fields={k:v[0] for k,v in parse_qs(request.post_data or '').items()};self.posts.append((path,fields))
            if path=='/api/lessons/login/':return route.fulfill(json=dict(retryAfter=60))
            if path=='/api/lessons/move/7/':
                self.lesson.update(start=local(day,'17:00'),end=local(day,'18:30'));return route.fulfill(json=dict(ok=True))
            if path=='/api/lessons/weekly/start/7/':
                self.series=[dict(id=3,active=True,weekday=2,clock='17:00',duration=90,source='en',target='es',learner='Max',skipped=[str(day+timedelta(days=7))])]
                self.lesson['series']=3;return route.fulfill(json=dict(ok=True))
            if path=='/api/lessons/weekly/stop/3/':
                self.series[0]['active']=False;return route.fulfill(json=dict(ok=True))
            if path=='/api/lessons/verify/':
                assert fields['code']=='123456';self.email=fields['email'];return route.fulfill(json={})
            assert path=='/api/lessons/reserve/',path
            reply=self.replies.pop(0) if self.replies else (201,dict(reference=7,routingState=''))
            return route.abort() if reply is None else route.fulfill(status=reply[0],json=reply[1])
        query={k:v[0] for k,v in parse_qs(url.query).items()}
        if path=='/api/it/schedule/':return route.fulfill(json=week(int(query['week'])))
        if path=='/api/lessons/availability/':
            self.asked.append((query['place'],query['duration']))
            return route.fulfill(json=dict(days={str(day):STARTS} if str(day).startswith(query['month']) else {},duration=int(query['duration']),
                today=str(now.date()),opens=360,closes=1440,routing=query['place']=='home'))
        if path=='/api/lessons/move/7/availability/':
            return route.fulfill(json=dict(days={str(day):STARTS} if str(day).startswith(query['month']) else {},duration=90,expectedStart=self.lesson['start'],expectedDuration=90))
        if path=='/api/lessons/cabinet/':
            return route.fulfill(json=dict(scope='lessons',csrf='token',email=self.email,name='Olga Test',now=now.astimezone(timezone.utc).isoformat(),
                profile=dict(name='Olga Test',phone='',language='',saveAddress=False,address={}),subscribed=False,reviewVersion=1,items=[self.lesson],
                weeklyVersion=1,weeklyAllowed=self.trusted,series=self.series))
        body={'/api/lessons/':self.catalog,'/api/lessons/session/':dict(csrf='token',email=self.email,bookings=[],
            profile=dict(name='Olga Test',phone='+34 612 345 678',language='',saveAddress=False,address={}) if self.email else None)}.get(path)
        route.fulfill(status=200 if body else 404,json=body or {})
    def last(self):
        path,fields=self.posts[-1];assert path=='/api/lessons/reserve/';return fields

def opened(browser,server,lang='en',width=1440,height=900,path='/lessons',**options):
    context=browser.new_context(viewport=dict(width=width,height=height),**options)
    context.add_init_script(f"if(!localStorage.getItem('i18nextLng'))localStorage.setItem('i18nextLng','{lang}')")
    context.route('**/*',server.handle)
    page=context.new_page();page.problems=[]
    page.on('pageerror',lambda e:page.problems.append(str(e)))
    page.goto(base+path,wait_until='domcontentloaded')
    expect(page.locator('.lesson-start .lesson-primary')).to_be_enabled(timeout=20000)
    return page
def booking(page):
    page.locator('.lesson-start .lesson-primary').click()
    return expect_form(page)
def expect_form(page):
    form=page.locator('.lesson-booking');expect(form).to_be_visible();return form
def take_slot(page,start='17:00'):
    """Choose a free hour in the public calendar, as a visitor does."""
    calendar=page.locator('.it-week-section');expect(calendar.locator('.it-week-grid')).to_be_visible(timeout=20000)
    calendar.locator('.it-week-arrows button').last.click()
    expect(calendar.locator('.it-week-slide-current')).to_have_attribute('data-week','1',timeout=10000)
    expect(calendar.locator('.it-week-slide-outgoing')).to_have_count(0)
    calendar.locator(f'.it-week-slot[data-date="{day}"][data-start="{start}"]').click()
    return expect_form(page)
def choose(form,field,name):
    form.locator(f'button[data-field="{field}"]').click();form.page.get_by_role('option',name=name,exact=True).click()
def person(form,index,name,age,level):
    form.locator(f'[data-field=person-{index}-name]').fill(name);form.locator(f'[data-field=person-{index}-age]').fill(age)
    choose(form,f'person-{index}-level',level)
def radio(form,value):form.locator(f'.it-choice:has(input[value="{value}"])').click()
def send(form):form.locator('>.lesson-primary').click()

if __name__=='__main__':
  with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'))

    # A free hour, one adult, the email code in between, nothing typed twice.
    server=Server();page=opened(browser,server);form=take_slot(page)
    expect(form.locator('.it-date-toggle')).to_contain_text('17:00')
    expect(form.locator('.it-reservation-range')).to_contain_text('17:00–18:00')
    radio(form,'90');expect(form.locator('.it-reservation-range')).to_contain_text('17:00–18:30')
    expect(form.locator('>.lesson-primary')).to_be_enabled();send(form)
    assert not server.posts
    expect(form.locator('[data-field=person-0-name]')).to_be_focused()
    expect(form.locator('.it-input-error')).to_have_count(5)
    person(form,0,'Anna','13','B1');form.locator('[name=phone_local]').fill('612345678')
    form.locator('[data-field=email]').fill('anna@example.invalid');send(form)
    expect(form.locator('.it-input-error')).to_have_count(1)
    form.locator('[data-field=person-0-age]').fill('30')
    form.locator('textarea').fill('Conversation');send(form)
    page.locator('.dc-auth-primary').click()
    page.locator('.dc-auth-digits input').first.fill('123456');page.locator('.dc-auth-primary').click()
    expect(form).to_be_visible();expect(form.locator('[data-field=person-0-name]')).to_have_value('Anna')
    expect(form.locator('input[type=email]')).to_be_disabled()
    # A lost answer: the repeat carries the same key.
    server.replies=[None,(201,dict(reference=7,routingState=''))]
    expect(form.locator('>.lesson-primary')).to_be_enabled();send(form)
    expect(page.locator('dialog .dc-auth-alert')).to_be_visible(timeout=10000);first=server.last();send(form)
    expect(page.locator('dialog[data-panel=sent] a.lesson-primary')).to_have_attribute('href','/lessons/account')
    sent=server.last();assert sent==first and len(sent['request_key'])==36,sent
    assert {k:sent[k] for k in ('source','target','duration','preferred','who','consultation_mode','phone','wishes')}==dict(source='en',target='es',
        duration='90',preferred=f'{day} 17:00',who='me',consultation_mode='online',phone='+34 612345678',wishes='Conversation')
    assert json.loads(sent['participants'])==[dict(name='Anna',age=30,level='B1')] and 'guardian_confirmed' not in sent or not sent.get('guardian_confirmed')
    assert ('online','60') in server.asked and ('online','90') in server.asked
    assert not page.problems,page.problems
    page.context.close();print('own lesson, email code, repeat without a second lesson',flush=True)

    # A child opens the fields of the responsible adult; home opens the address.
    server=Server(email='olga@example.invalid');page=opened(browser,server,path='/lessons?book=1');form=expect_form(page)
    expect(page).to_have_url(base+'/lessons')
    expect(form.locator('[data-field=person-0-name]')).to_have_value('Olga Test')
    expect(form.locator('[data-field=contact_name]')).to_have_count(0)
    radio(form,'child');expect(form.locator('[data-field=contact_name]')).to_have_value('Olga Test')
    expect(form.locator('[data-field=person-0-name]')).to_have_value('')
    person(form,0,'Max','9','A0 · from zero');choose(form,'contact_relation','Mother')
    radio(form,'home')
    for field,value in dict(city='Sabadell',province='Madrid',street='Carrer Gran',street_number='5').items():form.locator(f'input[name={field}]').fill(value)
    expect(form.locator('.it-area-note')).to_be_visible();expect(form.locator('>.lesson-primary')).to_be_disabled()
    form.locator('input[name=province]').fill('Barcelona');expect(form.locator('.it-area-note')).to_have_count(0)
    form.locator('.building-trigger').click();form.locator('.building-option').first.click()
    form.locator('.it-date-toggle').click()
    if monday.month!=day.month or now.month!=day.month:form.locator('.it-month-bar button').last.click()
    form.locator('.it-days button:not(:disabled)').first.click()
    # The day lists its free hours by part of the day; quarters show only when a gap opens there.
    hours=form.locator('.day-hours button');assert hours.all_inner_texts()==['10:15','10:30','11:00','17:00','17:30'],hours.all_inner_texts()
    expect(form.locator('.day-hours [role=group]')).to_have_count(2);expect(form.locator('input[name=preferred]')).to_have_value('')
    hours.first.click();expect(form.locator('.it-calendar-panel')).to_have_count(0);expect(form.locator('.it-date-toggle')).to_be_focused()
    expect(form.locator('input[name=preferred]')).to_have_value(f'{day} 10:15')
    expect(form.locator('>.lesson-primary')).to_be_enabled();send(form)
    expect(form.locator('[data-field=guardian_confirmed]')).to_be_focused();assert not server.posts
    form.locator('[data-field=guardian_confirmed]').check()
    server.replies=[(409,dict(errors=dict(preferred='routeTooFar')))];send(form)
    expect(form.locator('.it-route-online')).to_be_visible()
    choose(form,'target','German')
    form.locator('.it-date-toggle').click();expect(form.locator('.day-hours button[aria-pressed=true]')).to_have_text('10:15')
    form.locator('.day-hours button').last.click()
    expect(form.locator('>.lesson-primary')).to_be_enabled()
    server.replies=[(201,dict(reference=8,routingState='fallback'))];send(form)
    expect(page.locator('dialog[data-panel=sent] [role=status]')).to_be_visible();sent=server.last()
    assert sent['who']=='child' and sent['contact_relation']=='mother' and sent['guardian_confirmed']=='true' and sent['target']=='de'
    assert sent['city']=='Sabadell' and sent['address_kind']=='house' and sent['consultation_mode']=='home',sent
    assert not page.problems,page.problems
    page.context.close();print('child, adult fields, home address and served provinces',flush=True)

    # Two to four people, each with an own level.
    server=Server(email='olga@example.invalid');page=opened(browser,server);form=take_slot(page,'10:30');radio(form,'family')
    expect(form.locator('.lesson-member')).to_have_count(2);expect(form.locator('.lesson-remove')).to_have_count(0)
    form.locator('.lesson-add').click();expect(form.locator('[data-field=person-2-name]')).to_be_focused()
    form.locator('.lesson-add').click();expect(form.locator('.lesson-add')).to_have_count(0)
    for i,row in enumerate([('Ana','40','C1'),('Leo','44','I don’t know'),('Mia','15','A2'),('Tom','20','B2')]):person(form,i,*row)
    form.locator('.lesson-remove').nth(1).click();expect(form.locator('[data-field=person-1-name]')).to_have_value('Mia')
    form.locator('[data-field=guardian_confirmed]').check()
    form.locator('[data-field=person-1-age]').fill('18');expect(form.locator('[data-field=guardian_confirmed]')).to_have_count(0)
    expect(form.locator('>.lesson-primary')).to_be_enabled();send(form)
    expect(page.locator('dialog[data-panel=sent]')).to_be_visible();sent=server.last()
    assert [x['name'] for x in json.loads(sent['participants'])]==['Ana','Mia','Tom'] and sent['contact_name']=='Olga Test'
    page.keyboard.press('Escape');expect(page.locator('dialog[open]')).to_have_count(0)
    # Closing and opening again starts a clean form.
    form=booking(page);expect(form.locator('.lesson-member')).to_have_count(0)
    assert not page.problems,page.problems
    page.context.close();print('family of up to four',flush=True)

    # A closed pair, a pause and an older server never lead to a dead end.
    server=Server();server.catalog['closedPairs']=[['en','es']];page=opened(browser,server);form=booking(page)
    expect(form.locator('.it-area-note')).to_be_visible();expect(form.locator('>.lesson-primary')).to_be_disabled()
    form.locator('.it-area-note button').click();expect(page.locator('dialog[data-panel=ask] textarea')).to_have_value('English → Spanish\n')
    page.context.close()
    server=Server();server.catalog.pop('lessonBookingVersion');page=opened(browser,server)
    page.locator('.lesson-start .lesson-primary').click();expect(page.locator('dialog[data-panel=ask]')).to_be_visible();page.context.close()
    print('closed pair and older server',flush=True)

    # The account shows the whole lesson and moves it in its own calendar.
    server=Server(email='olga@example.invalid')
    server.lesson=dict(kind='lesson',id='7',status='confirmed',group='upcoming',start=local(day,'10:00'),end=local(day,'11:30'),duration=90,
        created=now.isoformat(),canCancel=True,canMove=True,moveSupported=True,canRepeat=True,series=None,canReview=False,review='',source='en',target='es',learner='Max',child=True,notes='',
        who='child',participants=[dict(name='Max',age=9,level='unknown')],consultationMode='home',name='Olga Test',phone='+34 612 345 678',wishes='School',
        address=dict(city='Sabadell',street='Carrer Gran',street_number='5'))
    page=browser.new_context(locale='en-US').new_page();page.context.route('**/*',server.handle);page.goto(base+'/lessons/account')
    expect(page.locator('.cab-booking')).to_contain_text('At your home',timeout=20000)
    page.locator('.cab-booking button').first.click()
    for text in ('Max · 9 years · I don’t know','Olga Test','+34 612 345 678','Carrer Gran, 5, Sabadell','School'):expect(page.locator('.cab-dialog')).to_contain_text(text)
    page.keyboard.press('Escape');page.locator('.cab-booking button').nth(1).click()
    page.locator('.cab-move-picker .day-hours button').get_by_text('17:00',exact=True).click();page.locator('.cab-dialog .cab-primary').click()
    expect(page.locator('.cab-booking')).to_contain_text('17:00',timeout=10000)
    path,fields=server.posts[-1];assert path=='/api/lessons/move/7/' and fields['preferred']==f'{day} 17:00' and fields['expectedDuration']=='90'
    # The same time every week, only after the owner has confirmed the client.
    card=page.locator('.cab-booking');expect(card).to_have_class('cab-booking cab-booking--next');expect(card.locator('.cab-kind')).to_contain_text('Next lesson · in ')
    card.get_by_role('button',name='Repeat',exact=True).click();expect(page.locator('.cab-dialog')).to_contain_text('Every week: Wednesday, 17:00')
    page.locator('.cab-dialog .cab-primary').click();weekly=page.locator('.cab-weekly section')
    expect(weekly).to_contain_text('Every week: Wednesday, 17:00');expect(weekly).to_contain_text('Busy, no lesson: ')
    path,fields=server.posts[-1];assert path=='/api/lessons/weekly/start/7/' and fields==dict(expectedStart=local(day,'17:00'),expectedDuration='90')
    expect(card.locator('.cab-weekly-mark')).to_be_visible();expect(card.get_by_role('button',name='Repeat',exact=True)).to_have_count(0)
    weekly.get_by_role('button').click();page.locator('.cab-dialog .cab-primary').click();expect(weekly).to_have_count(0)
    assert server.posts[-1][0]=='/api/lessons/weekly/stop/3/';expect(card.locator('.cab-weekly-mark')).to_have_count(0)
    server.trusted=False;page.locator('.cab-refresh').click()
    expect(page.locator('.cab-weekly-hint')).to_contain_text('when Denis confirms');expect(card.get_by_role('button',name='Repeat',exact=True)).to_have_count(0)
    server.trusted=True;server.series[0]['active']=True
    for lang in ('ru','uk','en','es','de'):
        page.locator('.cab-bar-actions select').select_option(lang);expect(page.locator('.cabinet-page')).to_have_attribute('lang',lang);expect(weekly).to_be_visible(timeout=10000)
        server.series[0]['active']=lang not in ('uk','es')
        for width in (320,360,390,671,768,941,1440,3840):
            page.set_viewport_size(dict(width=width,height=900));page.wait_for_timeout(50)
            cut=page.evaluate("""()=>[document.documentElement.scrollWidth>innerWidth?'page':'',...[...document.querySelectorAll('.cab-content :is(button,strong,p,h2,h3)')]
              .filter(e=>e.getClientRects().length&&e.scrollWidth>e.clientWidth+1&&getComputedStyle(e).display!=='inline').map(e=>e.className+e.textContent.slice(0,30))].filter(Boolean)""")
            assert not cut,(lang,width,cut)
        assert 'lessonCabinet.' not in page.locator('.cabinet-page').inner_text()
        server.series[0]['active']=True
    page.context.close();print('account: details, move and weekly lessons in five languages',flush=True)

    # Every language and width: nothing is cut or wider than its place.
    for lang in ('ru','uk','en','es','de'):
        page=opened(browser,Server(),lang,reduced_motion='reduce');form=booking(page)
        radio(form,'home');radio(form,'family');form.locator('.it-date-toggle').click();page.wait_for_timeout(400)
        if not form.locator('.it-days button:not(:disabled)').count():form.locator('.it-month-bar button').last.click()
        form.locator('.it-days button:not(:disabled)').first.click();expect(form.locator('.day-hours button')).to_have_count(5)
        for width in (320,360,390,480,701,768,1024,1440,3840):
            page.set_viewport_size(dict(width=width,height=900));page.wait_for_timeout(60)
            cut=page.evaluate("""()=>{const d=document.querySelector('dialog[open]'),box=d.getBoundingClientRect(),out=[];
              if(d.scrollWidth>d.clientWidth)out.push('dialog '+d.scrollWidth+'>'+d.clientWidth);
              for(const e of d.querySelectorAll('button,label,legend,small,strong,.it-choice,input')){if(!e.getClientRects().length)continue;const r=e.getBoundingClientRect();
                if(r.right>box.right+1||r.left<box.left-1||(!e.matches('input')&&e.scrollWidth>e.clientWidth+1&&getComputedStyle(e).display!=='inline'))out.push(e.className+' '+e.textContent.slice(0,40));}
              return out}""")
            assert not cut,(lang,width,cut[:6])
        assert 'lessonForm.' not in page.locator('dialog[open]').inner_text()
        assert not page.problems,page.problems
        page.context.close()
    print('five languages, 320 to 3840 px',flush=True)
    browser.close()
