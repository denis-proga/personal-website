"""Lessons first screen: language pair, turning cards, level note, all widths.
Only loopback resources and synthetic API responses, never production writes.
"""
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright, expect

base=os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1','localhost')
pairs=[('en','es'),('en','de'),('ru','es'),('uk','de'),('uk','es'),('es','de'),('es','en'),('de','es')]
payloads={
 '/api/lessons/':dict(directions=[dict(id=i,source=s,target=t,intro='',exercises=[]) for i,(s,t) in enumerate(pairs,1)],slots=[],reviews=[],
    lessonBookingVersion=1,reviewVersion=1,closedPairs=[]),
 '/api/lessons/session/':dict(csrf='token',email='',bookings=[]),
}
def week(offset):
    """A valid public week: busy every day 08:00-10:00, free from tomorrow on."""
    madrid=ZoneInfo('Europe/Madrid');now=datetime.now(madrid);first=now.date()-timedelta(days=now.weekday())+timedelta(weeks=offset)
    days=[first+timedelta(days=i) for i in range(7)]
    return dict(version=1,week=offset,weekStart=str(first),today=str(now.date()),now=now.astimezone(timezone.utc).isoformat(),opens=360,closes=1440,
        days=[dict(date=str(d),busy=[[480,600]],starts=list(range(600,1381,30)) if d>now.date() else []) for d in days])
TOP='.deck-scene'

def opened(browser,lang='en',width=1440,height=900,**options):
    context=browser.new_context(viewport=dict(width=width,height=height),**options)
    context.add_init_script(f"if(!localStorage.getItem('i18nextLng'))localStorage.setItem('i18nextLng','{lang}')")
    def handle(route):
        url=urlparse(route.request.url)
        if url.hostname not in ('127.0.0.1','localhost'):return route.abort()
        if url.path.startswith('/api/'):
            assert route.request.method=='GET'
            body=payloads.get(url.path)
            if url.path=='/api/it/schedule/':body=week(int(parse_qs(url.query)['week'][0]))
            return route.fulfill(status=200 if body else 404,json=body or {})
        route.continue_()
    context.route('**/*',handle)
    page=context.new_page();page.problems=[]
    page.on('pageerror',lambda e:page.problems.append(str(e)))
    page.goto(base+'/lessons',wait_until='domcontentloaded')
    expect(page.locator('.lesson-start .lesson-primary')).to_be_enabled(timeout=20000)
    return page

def card(page,code,timeout=6000):
    expect(page.locator(TOP)).to_have_attribute('data-card',code,timeout=timeout)
    page.wait_for_function("()=>!document.querySelector('.deck-card').getAnimations().length")
    # The picture that really faces the visitor, not only the stored state.
    shown=page.evaluate("""()=>{const r=document.querySelector('.deck-scene').getBoundingClientRect();
      const m=new DOMMatrix(getComputedStyle(document.querySelector('.deck-card')).transform);
      return document.querySelectorAll('.deck-face img')[m.m11>0?0:document.querySelectorAll('.deck-face img').length-1].src}""")
    assert f'/card-{code}-' in shown,(code,shown)

def values(page):return page.locator('.lesson-select-trigger').all_inner_texts()
def pick(page,which,name):
    page.locator('.lesson-select-trigger').nth(which).click()
    assert page.get_by_role('option').count()==5
    page.get_by_role('option',name=name,exact=True).click()

with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'))
    page=opened(browser)
    assert values(page)==['Spanish','English'];card(page,'es')
    # One click is one card, all five go round, quick clicks are not lost.
    for code in ('en','uk','ru','de','es'):
        page.locator(TOP).click();card(page,code)
    for _ in range(3):page.locator(TOP).click(delay=10)
    card(page,'ru')
    assert values(page)==['Spanish','English']
    page.reload(wait_until='domcontentloaded');card(page,'ru')
    page.locator(TOP).focus();page.keyboard.press('ArrowLeft');card(page,'uk')
    page.keyboard.press('Enter');card(page,'ru')
    # Every dot belongs to one country and turns the deck straight to it.
    dots=page.locator('.lesson-deck figcaption button')
    assert dots.evaluate_all("(a)=>a.map(e=>e.getAttribute('aria-label'))")==['Spanish','English','Ukrainian','Russian','German']
    for index,code in ((4,'de'),(0,'es'),(2,'uk'),(3,'ru')):
        dots.nth(index).click();card(page,code);expect(dots.nth(index)).to_have_attribute('aria-current','true')
    print('cards turn, keep up with quick clicks and survive reload',flush=True)

    # Dragging: a short pull falls back, a long one turns, no extra click.
    box=page.locator(TOP).bounding_box();y=box['y']+box['height']/2
    def drag(dx):
        x=box['x']+box['width']/2-dx/2
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+dx/2,y,steps=6);page.mouse.move(x+dx,y,steps=6);page.mouse.up()
    drag(-60);card(page,'ru')
    drag(-380);card(page,'de')
    drag(380);card(page,'ru')
    page.locator(TOP).click();card(page,'de')
    print('drag follows the pointer and settles',flush=True)

    # The chosen language turns the deck; equal languages swap places.
    pick(page,0,'German');assert values(page)==['German','English'];card(page,'de')
    pick(page,1,'German');assert values(page)==['English','German'];card(page,'en')
    pick(page,1,'English');assert values(page)==['German','English'];card(page,'de')
    trigger=page.locator('.lesson-select-trigger').first
    trigger.focus();page.keyboard.press('ArrowDown');page.keyboard.press('ArrowDown');page.keyboard.press('Enter')
    assert values(page)==['English','German'];card(page,'en')
    trigger.click();page.keyboard.press('Escape')
    expect(page.locator('.lesson-select-list')).to_have_count(0);expect(trigger).to_be_focused()
    # The chosen pair reaches the form; a closed one still lets the visitor write.
    pick(page,0,'Spanish');pick(page,1,'Ukrainian');page.locator('.lesson-start .lesson-primary').click()
    form=page.locator('dialog[open] .lesson-booking');expect(form.locator('.lesson-select-trigger').first).to_have_text('Spanish')
    expect(form.locator('.lesson-select-trigger').nth(1)).to_have_text('Ukrainian')
    page.keyboard.press('Escape');expect(page.locator('dialog[open]')).to_have_count(0)
    page.locator('.lesson-link').click();expect(page.locator('dialog[data-panel=level] h2')).to_be_visible()
    page.locator('dialog .lesson-primary').click();expect(page.locator('dialog .lesson-booking')).to_be_visible()
    assert not page.problems,page.problems
    page.context.close()
    print('five languages in both lists, swap, booking and level note',flush=True)

    # Site language is the default explanation language; the layout keeps shape.
    own=dict(ru='Русский',uk='Українська',en='English',es='Español',de='Deutsch')
    for lang in own:
        page=opened(browser,lang)
        assert values(page)[1]==own[lang],(lang,values(page))
        if lang in ('es','uk'):assert values(page)[0]==dict(es='Inglés',uk='Іспанська')[lang],values(page)
        for width in (320,360,390,768,861,1024,1280,1920,3840):
            page.set_viewport_size(dict(width=width,height=900));page.wait_for_timeout(60)
            wide=page.evaluate("()=>[document.documentElement.scrollWidth,innerWidth]");assert wide[0]<=wide[1],(lang,width,wide)
            cut=page.locator('.lesson-hero :is(h1,p,button,.lesson-select-label)').evaluate_all(
              "(a)=>a.filter(e=>!e.matches('.deck-scene')&&e.scrollWidth>e.clientWidth+1).map(e=>e.className+e.textContent)")
            assert not cut,(lang,width,cut)
        assert not page.problems,page.problems
        page.context.close()
    # The shared calendar in the lessons palette. Grey is time, never a day head.
    for width in (1440,390):
        page=opened(browser,'ru',width,900,has_touch=width<600)
        calendar=page.locator('.it-week-section');expect(calendar.locator('.it-week-grid')).to_be_visible(timeout=20000)
        assert calendar.evaluate("e=>e.previousElementSibling.matches('.lesson-hero')")
        edges=page.locator('.lesson-hero,.it-week-section').evaluate_all('(a)=>a.map(e=>[e.getBoundingClientRect().left,e.getBoundingClientRect().right])')
        assert edges[0]==edges[1],edges
        expect(calendar.locator('.it-week-day:visible')).to_have_count(7 if width==1440 else 1)
        paint=lambda selector:page.locator(selector).evaluate_all('(a)=>[...new Set(a.map(e=>getComputedStyle(e).backgroundColor))]')
        assert all(c=='rgb(255, 254, 250)' for c in paint('.it-week-day:not(.is-today) .it-week-day-head')),width
        assert paint('.it-week-key-past')==['rgb(217, 219, 213)']
        # Next week always has free time, whatever weekday the test runs on.
        calendar.locator('.it-week-arrows button').last.click()
        expect(calendar.locator('.it-week-slide-current')).to_have_attribute('data-week','1',timeout=10000)
        expect(calendar.locator('.it-week-stage')).to_have_attribute('aria-busy','false')
        expect(calendar.locator('.it-week-slide-outgoing')).to_have_count(0)
        if width<600:calendar.locator('.it-week-day-picker button').nth(3).tap()
        day=week(1)['days'][3]['date'];slot=calendar.locator(f'.it-week-slot[data-date="{day}"][data-start="17:00"]')
        slot.tap() if width<600 else slot.click()
        dialog=page.locator('dialog[open]');expect(dialog.locator('h2')).to_have_text('Записаться на урок')
        expect(dialog.locator('.it-date-toggle')).to_contain_text(str(int(day[-2:]))+' ');expect(dialog.locator('.it-date-toggle')).to_contain_text('17:00')
        page.keyboard.press('Escape');page.locator('.lessons-page footer button').last.click()
        expect(dialog.locator('textarea')).to_have_value('')
        assert not page.problems,page.problems
        page.context.close()
    print('lessons calendar: palette, one day on phones, chosen hour reaches the form',flush=True)
    page=opened(browser,'ru',390,844,reduced_motion='reduce')
    page.locator(TOP).click();card(page,'en');assert page.evaluate('document.getAnimations().length')==0
    page.context.close()
    print('five site languages, 320 to 3840 px, reduced motion',flush=True)
    browser.close()
