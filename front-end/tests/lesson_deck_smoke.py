"""Lessons first screen: language pair, turning cards, level note, all widths.
Only loopback resources and synthetic API responses, never production writes.
"""
import os
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, expect

base=os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1','localhost')
pairs=[('en','es'),('en','de'),('ru','es'),('uk','es'),('es','en'),('de','es')]
payloads={
 '/api/lessons/':dict(directions=[dict(id=i,source=s,target=t,intro='',exercises=[]) for i,(s,t) in enumerate(pairs,1)],slots=[],reviews=[]),
 '/api/lessons/session/':dict(csrf='token',email='',bookings=[]),
}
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
    # A pair closed for booking still lets the visitor write.
    pick(page,1,'Ukrainian');page.locator('.lesson-start .lesson-primary').click()
    expect(page.locator('dialog textarea')).to_have_value('Ukrainian → English\n');page.keyboard.press('Escape')
    pick(page,0,'Spanish');page.locator('.lesson-start .lesson-primary').click()
    expect(page.locator('dialog .lesson-slots')).to_be_visible()
    toggles=page.locator('dialog .lesson-actions button');toggles.nth(1).click();page.mouse.move(1,1);page.wait_for_timeout(300)
    paint=toggles.evaluate_all('(b)=>b.map(x=>getComputedStyle(x).backgroundColor)')
    assert paint==['rgb(250, 248, 243)','rgb(37, 79, 61)'],paint
    page.keyboard.press('Escape')
    page.locator('.lesson-link').click();expect(page.locator('dialog[data-panel=level] h2')).to_be_visible()
    page.locator('dialog .lesson-primary').click();expect(page.locator('dialog .lesson-slots')).to_be_visible()
    assert not page.problems,page.problems
    page.context.close()
    print('five languages in both lists, swap, booking and level note',flush=True)

    # Site language is the default explanation language; the layout keeps shape.
    own=dict(ru='Русский',uk='Українська',en='English',es='Español',de='Deutsch')
    for lang in own:
        page=opened(browser,lang)
        assert values(page)[1]==own[lang],(lang,values(page))
        for width in (320,360,390,768,861,1024,1280,1920,3840):
            page.set_viewport_size(dict(width=width,height=900));page.wait_for_timeout(60)
            wide=page.evaluate("()=>[document.documentElement.scrollWidth,innerWidth]");assert wide[0]<=wide[1],(lang,width,wide)
            cut=page.locator('.lesson-hero :is(h1,p,button,.lesson-select-label)').evaluate_all(
              "(a)=>a.filter(e=>!e.matches('.deck-scene')&&e.scrollWidth>e.clientWidth+1).map(e=>e.className+e.textContent)")
            assert not cut,(lang,width,cut)
        assert not page.problems,page.problems
        page.context.close()
    page=opened(browser,'ru',390,844,reduced_motion='reduce')
    page.locator(TOP).click();card(page,'en');assert page.evaluate('document.getAnimations().length')==0
    page.context.close()
    print('five site languages, 320 to 3840 px, reduced motion',flush=True)
    browser.close()
