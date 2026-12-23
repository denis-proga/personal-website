"""Public copy renders before *any* Django response. Live empty response wins."""
import os
from urllib.parse import urlparse
from datetime import datetime, timezone
from playwright.sync_api import sync_playwright, expect

base=os.environ.get('PORTFOLIO_TEST_URL','http://127.0.0.1:4173').rstrip('/')
assert urlparse(base).hostname in ('127.0.0.1','localhost')
now=datetime.now(timezone.utc)
entries=[dict(id=i+1,rating=5 if i!=1 else 2,name='Public name',
    text='Cold-start review 🙂\n\n'+('Long explanation. '*70 if i==0 else f'Review {i}'),
    format='remote',date=now.isoformat()) for i in range(6)]
group=dict(total=6,average=4.5,distribution={'1':0,'2':1,'3':0,'4':0,'5':5},complete=True,items=entries)
empty=dict(total=0,average=None,distribution={str(n):0 for n in range(1,6)},complete=True,items=[])
snapshot=dict(version=1,publishedAt=int(now.timestamp()*1000),it=group,lessons=empty)
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),
        args=['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
    ctx=browser.new_context(viewport={'width':1280,'height':900})
    ctx.add_init_script("localStorage.setItem('i18nextLng','en')")
    ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
    ctx.route('**/portfolio-reviews-v1.json',lambda r:r.fulfill(json=snapshot))
    state={'online':False}
    def api(route):
        path=urlparse(route.request.url).path
        if state['online'] and path=='/api/it/reviews/':
            route.fulfill(json=dict(version=1,count=0,page=1,pages=1,**empty))
        else:
            route.fulfill(status=503,json={})
    ctx.route('**/api/**',api)
    page=ctx.new_page()
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(base+'/it',wait_until='domcontentloaded')
    section=page.locator('.dc-public-reviews')
    cards=section.locator(':scope > .dc-reviews-grid .dc-review-card')
    expect(cards).to_have_count(3,timeout=10000)
    expect(section.locator(':scope > .dc-reviews-copy')).to_be_visible()
    section.locator('.dc-reviews-bottom button').click()
    listing=section.locator('.dc-reviews-dialog[open]')
    expect(listing.locator('.dc-review-card')).to_have_count(4)
    listing.locator('.dc-reviews-pagination button').last.click()
    expect(listing.locator('.dc-review-card')).to_have_count(2)
    listing.locator('.dc-reviews-filters select').first.select_option('2')
    expect(listing.locator('.dc-review-card')).to_have_count(1)
    listing.locator('.dc-review-card .dc-review-hit').click()
    detail=section.locator('.dc-review-detail-dialog[open]')
    expect(detail).to_be_visible()
    # Full detail above the list; animate back to source with matching filter.
    page.wait_for_timeout(400)
    detail.locator('.dc-reviews-close').click()
    expect(detail).to_have_count(0)
    expect(listing.locator('.dc-reviews-filters select').first).to_have_value('2')
    listing.locator('.dc-review-card .dc-review-hit').click()
    expect(detail).to_be_visible()
    page.wait_for_timeout(400)
    page.mouse.click(5,5)
    expect(detail).to_have_count(0)
    expect(listing).to_be_visible()
    page.keyboard.press('Escape')
    expect(listing).to_have_count(0)
    expect(cards).to_have_count(3)
    # Once Django confirms the previously published copy has been withdrawn,
    # neither stale cards nor an already opened stale detail can remain.
    cards.first.locator('.dc-review-hit').click()
    expect(detail).to_be_visible()
    state['online']=True
    expect(section.locator(':scope > .dc-reviews-empty')).to_be_visible(timeout=20000)
    expect(detail).to_have_count(0)
    expect(cards).to_have_count(0)
    expect(section.locator(':scope > .dc-reviews-copy')).to_have_count(0)
    assert not errors,errors
    print('Independent review snapshot, offline filters, animated detail, live empty overrides stale copy',flush=True)
    ctx.close()
    browser.close()
