"""Small, bounded Geoapify proxy. No addresses in logs or persistent cache.

The database stores only one quota row. City results (not user addresses)
are cached in process memory with a finite size. Each provider attempt,
including a transliteration retry or uncertain response, consumes a credit.
"""
from datetime import timedelta, timezone as utc
import hashlib
import json
import re
import time
import unicodedata

import requests
from django.conf import settings
from django.core import signing
from django.core.cache import caches
from django.db import DatabaseError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .models import LocationBudget

COUNTRIES = frozenset(('ES', 'UA', 'RU', 'DE', 'GB', 'US'))
LANGUAGES = frozenset(('ru', 'uk', 'es', 'de', 'en'))
PROVIDER = 'https://api.geoapify.com/v1/geocode/autocomplete'
CITY_SALT = 'dc-location-city-v1'
LIMIT = 5
MAX_BYTES = 96 * 1024
# INE official province names, with common map aliases. Only this small
# administrative vocabulary is bundled, never a table of settlements.
# https://www.ine.es/daco/daco42/codmun/cod_provincia.htm
PROVINCES = (
    'Albacete|Alicante/Alacant|Almería|Álava/Araba|Asturias|Ávila|Badajoz|'
    'Illes Balears/Islas Baleares/Balears, Illes|Barcelona|Bizkaia/Vizcaya|'
    'Burgos|Cáceres|Cádiz|Cantabria|Castellón/Castelló|Ciudad Real|Córdoba|'
    'A Coruña/La Coruña/Coruña, A|Cuenca|Gipuzkoa/Guipúzcoa|Girona/Gerona|'
    'Granada|Guadalajara|Huelva|Huesca|Jaén|León|Lleida/Lérida|Lugo|Madrid|'
    'Málaga|Murcia|Navarra/Nafarroa|Ourense/Orense|Palencia|Las Palmas/Palmas, Las|'
    'Pontevedra|La Rioja/Rioja, La|Salamanca|Santa Cruz de Tenerife|Segovia|'
    'Sevilla|Soria|Tarragona|Teruel|Toledo|Valencia/València|Valladolid|'
    'Zamora|Zaragoza|Ceuta|Melilla'
)
SINGLE_PROVINCE_STATES = frozenset(('asturias','cantabria','madrid','murcia','navarra','la rioja',
    'illes balears','islas baleares','ceuta','melilla'))


def configured():
    return bool(settings.GEOAPIFY_API_KEY)


def normalized(value):
    return ''.join(ch for ch in unicodedata.normalize('NFKD', value.casefold())
                   if not unicodedata.combining(ch)).strip()


def clean_text(value, limit, *, digits=False):
    if not isinstance(value, str) or len(value) > limit:
        return ''
    value = ' '.join(unicodedata.normalize('NFC', value).split())
    if not value or not any(ch.isalpha() for ch in value):
        return ''
    for ch in value:
        if ch.isalpha() or unicodedata.category(ch).startswith('M') or ch in " .-'’·":
            continue
        if digits and ch.isdecimal():
            continue
        return ''
    return value


def short(value, limit):
    """Bound and strip control characters from untrusted provider fields."""
    if not isinstance(value, str):
        return ''
    return ' '.join(''.join(ch for ch in value if not unicodedata.category(ch).startswith('C')).split())[:limit]


def key_for(*values):
    return hashlib.sha256('\x1f'.join(str(v) for v in values).encode('utf-8')).hexdigest()


def bump(cache, key, ttl):
    cache.add(key, 0, timeout=ttl)
    try:
        return cache.incr(key)
    except ValueError:  # an evicted key must not yield a server error
        cache.add(key, 1, timeout=ttl)
        return 1


def admit(request):
    """Cheap local load shedding, before the durable provider quota."""
    now = int(time.time())
    cache = caches['location_limits']
    # Never trust a client-supplied forwarding header. A shared proxy may
    # conservatively limit the group; manual address entry still works.
    ip = key_for(request.META.get('REMOTE_ADDR',''))
    return (bump(cache, f'client:{ip}:{now//60}', 65) <= 24
            and bump(cache, f'ingress:{now}', 3) <= 8)


def take_credit():
    """Serialize only this quota row, and release it before the network call."""
    with transaction.atomic():
        row = LocationBudget.objects.select_for_update().get(pk=1)
        now = timezone.now()
        day = now.astimezone(utc.utc).date()
        if row.day != day:
            row.day, row.daily_used = day, 0
        if not row.burst_started or now - row.burst_started >= timedelta(seconds=1):
            row.burst_started, row.burst_used = now, 0
        if row.daily_used >= settings.LOCATION_DAILY_LIMIT or row.burst_used >= 2:
            return False
        row.daily_used += 1
        row.burst_used += 1
        row.save(update_fields=['day','daily_used','burst_started','burst_used'])
        return True


class Unavailable(Exception):
    pass


class Limited(Exception):
    pass


def fetch_payload(params):
    # Bound response size and total read time; never log URL (contains secret
    # and query) or provider response. Redirects cannot forward the API key.
    start = time.monotonic()
    try:
        with requests.get(PROVIDER, params={**params,'apiKey':settings.GEOAPIFY_API_KEY},
                          timeout=(1.5, 2.5), stream=True, allow_redirects=False) as response:
            if response.status_code == 429:
                raise Limited
            if response.status_code != 200:
                raise Unavailable
            data = bytearray()
            for chunk in response.iter_content(chunk_size=8192):
                data.extend(chunk)
                if len(data) > MAX_BYTES or time.monotonic()-start > 4:
                    raise Unavailable
        parsed = json.loads(data)
        if not isinstance(parsed, dict) or not isinstance(parsed.get('results'), list):
            raise Unavailable
        return parsed['results'][:LIMIT]
    except (requests.RequestException, ValueError, UnicodeError):
        raise Unavailable from None


def province_name(row):
    # Prefer actual province-level data. A comarca/county or an autonomous
    # community with several provinces must never be guessed as a province.
    names = {normalized(alias): group.split('/')[0] for group in PROVINCES.split('|') for alias in group.split('/')}
    def match(value):
        value = normalized(short(value,120))
        for prefix in ('provincia de ', 'province of ', 'provincia ', 'comunidad de ', 'region de '):
            if value.startswith(prefix):
                value = value[len(prefix):]
        return names.get(value, '')
    for field in ('state_district','county'):
        result = match(row.get(field))
        if result:
            return result
    state = normalized(short(row.get('state'),120))
    if state.startswith('comunidad de '):
        state=state[len('comunidad de '):]
    if state.startswith('region de '):
        state=state[len('region de '):]
    return names.get(state,'') if state in SINGLE_PROVINCE_STATES else ''


def transliteration(q, country):
    """One conservative script fallback, not an alias database or guarantee."""
    if country in ('UA','RU') and re.fullmatch(r"[a-zA-Z .'-]+",q):
        table = {'shch':'щ','sch':'щ','ch':'ч','sh':'ш','zh':'ж','kh':'х','ts':'ц',
                 'ya':'я','yu':'ю','ye':'є' if country=='UA' else 'е',
                 'yi':'ї' if country=='UA' else 'ы'}
        letters = {
            'a':'а','b':'б','v':'в','g':'ґ' if country=='UA' else 'г','d':'д','e':'е',
            'z':'з','i':'і' if country=='UA' else 'и','j':'й','k':'к','l':'л','m':'м',
            'n':'н','o':'о','p':'п','r':'р','s':'с','t':'т','u':'у','f':'ф',
            'h':'г' if country=='UA' else 'х','c':'ц','y':'и' if country=='UA' else 'ы',
            'x':'кс','w':'в','q':'к'}
        source=q.lower()
        for token,char in letters.items():
            table.setdefault(token,char)
        return re.sub('|'.join(sorted(table,key=len,reverse=True)),
                       lambda m:table[m.group()],source)
    if country not in ('UA','RU') and re.search('[А-Яа-яІіЇїЄєҐґ]',q):
        table=dict(zip('абвгдежзийклмнопрстуфхцчшщъыьэюяіїєґ',
            ['a','b','v','g','d','e','zh','z','i','y','k','l','m','n','o','p','r','s','t','u','f',
             'kh','ts','ch','sh','shch','','y','','e','yu','ya','i','yi','ye','g']))
        return ''.join(table.get(ch,ch) for ch in q.lower())
    return ''


def provider_results(params):
    if caches['location_limits'].get('provider-paused'):
        raise Unavailable
    if not take_credit():
        raise Limited
    try:
        return fetch_payload(params)
    except (Unavailable,Limited):
        # No retry storm when the upstream is down or rejecting a quota.
        caches['location_limits'].set('provider-paused',True,timeout=30)
        raise


def project(rows, country, kind, city='', province='', bound=False):
    result=[]
    seen=set()
    for row in rows:
        if not isinstance(row,dict) or short(row.get('country_code'),2).upper()!=country:
            continue
        if row.get('result_type')!=kind:
            continue
        name=short(row.get('city') or row.get('name'),120) if kind=='city' else short(row.get('street'),160)
        if not name or not clean_text(name,160,digits=kind=='street'):
            continue
        region=short(row.get('state'),120)
        province_value=province_name(row) if country=='ES' else short(row.get('county'),120)
        found_city=short(row.get('city'),120)
        if kind=='street':
            # Strict place restriction when available. Name fallback for
            # old/manually entered addresses never offers a different town.
            if not bound and (normalized(found_city)!=normalized(city) or
                    (province and normalized(province_value)!=normalized(province))):
                continue
            if bound and found_city and normalized(found_city)!=normalized(city):
                continue
        place_id=short(row.get('place_id'),256)
        if not re.fullmatch('[a-zA-Z0-9]{1,256}',place_id):
            place_id=''
        identity=(normalized(name),normalized(province_value),normalized(region))
        if identity in seen:
            continue
        seen.add(identity)
        source=row.get('datasource')
        attribution=short(source.get('attribution'),180) if isinstance(source,dict) else ''
        result.append(dict(name=name,country=country,province=province_value,region=region,
                           city=found_city or (name if kind=='city' else city),
                           placeId=place_id if kind=='city' else '',attribution=attribution))
    return result[:LIMIT]


def response_rows(rows):
    results=[]
    for row in rows:
        item={k:v for k,v in row.items() if k!='placeId'}
        item['cityToken']=signing.dumps({'country':row['country'],'city':row['name'],'province':row['province'],
            'place':row['placeId']},salt=CITY_SALT) if row['placeId'] else ''
        results.append(item)
    return results


def trusted_place(token,country,city,province):
    if not token or len(token)>1000:
        return ''
    try:
        data=signing.loads(token,salt=CITY_SALT,max_age=86400)
        if (isinstance(data,dict) and data.get('country')==country and
            data.get('city')==city and data.get('province')==province and
            isinstance(data.get('place'),str) and re.fullmatch('[a-zA-Z0-9]{1,256}',data['place'])):
            return data['place']
    except (signing.BadSignature,ValueError,TypeError):
        pass
    return ''


@never_cache
@require_POST
def location_search(request):
    if not configured():
        return JsonResponse({'status':'unavailable','results':[]},status=503)
    fields=('q','kind','country','lang','city','province','cityToken')
    data=request.POST
    if (set(data)-set(fields) or any(len(data.getlist(k))!=1 for k in data)):
        return JsonResponse({'status':'invalid','results':[]},status=400)
    kind,country,lang=data.get('kind'),data.get('country'),data.get('lang')
    street=kind=='street'
    q=clean_text(data.get('q'),100,digits=street)
    city=clean_text(data.get('city',''),120)
    province=clean_text(data.get('province',''),120)
    if (kind not in ('city','street') or country not in COUNTRIES or lang not in LANGUAGES
            or len(q)<3 or (street and (country!='ES' or not city or request.client_scope!='it'))
            or (not street and set(data).intersection(('city','province','cityToken')))):
        return JsonResponse({'status':'invalid','results':[]},status=400)
    try:
        if not admit(request):
            raise Limited
        # The email, phone, house number and apartment fields aren't part of this
        # endpoint. City cache keys are digests; only bounded city projections
        # are stored, never full addresses or query strings.
        city_cache=caches['location_queries']
        key=key_for(country,lang,q.casefold())
        rows=city_cache.get(key) if not street else None
        if rows is None:
            place=trusted_place(data.get('cityToken',''),country,city,province) if street else ''
            text=', '.join(x for x in (q,city,province) if x) if street else q
            filters='countrycode:'+country.lower()+('|place:'+place if place else '')
            params={'text':text,'type':kind,'lang':lang,'limit':str(LIMIT),'format':'json','filter':filters}
            rows=project(provider_results(params),country,kind,city,province,bool(place))
            if not street and not rows:
                alternative=transliteration(q,country)
                if alternative and normalized(alternative)!=normalized(q):
                    try:
                        rows=project(provider_results({**params,'text':alternative}),country,kind)
                    except (Limited,Unavailable):
                        # First request succeeded; don't turn an empty result
                        # into a retry loop just because fallback was limited.
                        return JsonResponse({'status':'ok','results':[]})
            if not street:
                city_cache.set(key,rows,timeout=86400 if rows else 300)
        return JsonResponse({'status':'ok','results':response_rows(rows)})
    except Limited:
        return JsonResponse({'status':'limited','results':[]},status=429)
    except (Unavailable,DatabaseError):
        return JsonResponse({'status':'unavailable','results':[]},status=503)
