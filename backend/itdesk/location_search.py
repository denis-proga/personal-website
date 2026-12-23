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
ADDRESS_LIMIT = 12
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
        if digits and (ch.isdecimal() or ch in ",/"):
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
        return parsed['results'][:ADDRESS_LIMIT]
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


def province_suggestions(q):
    """Reuse the small official province vocabulary, without provider credits."""
    needle = normalized(q)
    matches = []
    for group in PROVINCES.split('|'):
        names = group.split('/')
        aliases = [normalized(name) for name in names]
        score = 0 if needle in aliases else 1 if any(a.startswith(needle) for a in aliases) else 2
        if any(needle in alias for alias in aliases):
            matches.append((score, names[0]))
    return [
        dict(name=name,country='ES',province=name,region='',city='',street='',
             streetNumber='',postalCode='',placeId='',attribution='')
        for _, name in sorted(matches)[:LIMIT]
    ]


def clean_number(value):
    """Permit house numbers/ranges, not contact numbers or apartment details."""
    if not isinstance(value,str) or len(value)>20:
        return ''
    value=value.strip()
    return value if re.fullmatch(r"[0-9]{1,5}(?:[-/][0-9]{1,5})?(?:\s*[a-zA-Z]{1,4})?",value) else ''


def typed_house_number(query, street=''):
    pattern=r"(?:\s|,)\s*([0-9]{1,5}(?:[-/][0-9]{1,5})?(?:\s?(?:[a-zA-Z]|bis))?)$"
    def suffix(value):
        match=re.search(pattern,value.strip(),flags=re.IGNORECASE)
        return match.group(1).lower() if match else ''
    number=suffix(query)
    return number if number!=suffix(street) else ''


def canonical_province(value):
    needle=normalized(value)
    for group in PROVINCES.split('|'):
        names=group.split('/')
        if needle in (normalized(name) for name in names):
            return normalized(names[0])
    return needle


def same_street(a,b):
    # Provider street labels may include a Catalan or Spanish road prefix.
    def key(value):
        value=normalized(value)
        value=re.sub(r"^(?:(?:carrer|calle|avinguda|avenida|passeig|paseo|placa|plaza)[ .]+|c/\s*)","",value)
        value=re.sub(r"^(?:de la |del |de |d['’]|la |el )","",value)
        return re.sub(r"[^\w]","",value)
    return bool(key(a)) and key(a)==key(b)


def project(rows, country, kind, city='', province='', bound=False, street='', number=''):
    result=[]
    seen=set()
    for row in rows:
        if not isinstance(row,dict) or short(row.get('country_code'),2).upper()!=country:
            continue
        result_type=row.get('result_type')
        region=short(row.get('state'),120)
        province_value=province_name(row) if country=='ES' else short(row.get('county'),120)
        locations=[short(row.get(field),120) for field in ('city','town','village','municipality')]
        found_city=next((v for v in locations if v),'')
        street_name=''
        house=''
        postal=''
        if kind=='city':
            if result_type!='city':
                continue
            name=short(row.get('city') or row.get('name'),120)
            if not name or not clean_text(name,120):
                continue
        else:
            # Geoapify may return a street, building, or an addressed amenity
            # for a street search. Never display a POI name as the street.
            if result_type not in ('street','building','amenity'):
                continue
            street_name=short(row.get('street') or (row.get('name') if result_type=='street' else ''),160)
            if not clean_text(street_name,160,digits=True):
                continue
            # Postal/municipal metadata is sometimes missing. Missing is not
            # contradictory; a different known city/province still is.
            matches_city=any(normalized(v)==normalized(city) for v in locations if v)
            if not matches_city and (found_city or not bound):
                continue
            if province and province_value and canonical_province(province_value)!=canonical_province(province):
                continue
            found_city=city
            # A street result's representative house number or postcode is
            # not evidence of an actual building; only use address results.
            house=clean_number(row.get('housenumber')) if result_type!='street' else ''
            if result_type!='street' and not house:
                continue
            postcode=short(row.get('postcode'),16)
            postal=postcode if house and re.fullmatch('[0-9]{5}',postcode) else ''
            if kind=='street' and house:
                requested=typed_house_number(number,street_name)
                if requested and not normalized(house).replace(' ','').startswith(requested.replace(' ','')):
                    continue
            if kind=='number':
                if not house or not same_street(street,street_name):
                    continue
                if not normalized(house).replace(' ','').startswith(normalized(number).replace(' ','')):
                    continue
            name=house if kind=='number' else street_name
        place_id=short(row.get('place_id'),256)
        if not re.fullmatch('[a-zA-Z0-9]{1,256}',place_id):
            place_id=''
        identity=(normalized(name),normalized(street_name),normalized(house),
                  normalized(province_value),normalized(found_city),normalized(region))
        if identity in seen:
            continue
        seen.add(identity)
        source=row.get('datasource')
        attribution=short(source.get('attribution'),180) if isinstance(source,dict) else ''
        result.append(dict(name=name,country=country,province=province_value,region=region,
                           city=found_city or (name if kind=='city' else city),
                           street=street_name,streetNumber=house,postalCode=postal,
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
    fields=('q','kind','country','lang','city','province','cityToken','street')
    data=request.POST
    if (set(data)-set(fields) or any(len(data.getlist(k))!=1 for k in data)):
        return JsonResponse({'status':'invalid','results':[]},status=400)
    kind,country,lang=data.get('kind'),data.get('country'),data.get('lang')
    address_search=kind in ('street','number')
    q=clean_number(data.get('q')) if kind=='number' else clean_text(data.get('q'),100,digits=kind=='street')
    city=clean_text(data.get('city',''),120)
    province=clean_text(data.get('province',''),120)
    street=clean_text(data.get('street',''),160,digits=True)
    min_length=1 if kind=='number' else 2 if kind=='province' else 3
    if (kind not in ('city','province','street','number') or country not in COUNTRIES or lang not in LANGUAGES
            or len(q)<min_length
            or (kind in ('province','street','number') and (country!='ES' or request.client_scope!='it'))
            or (address_search and not city)
            or (kind=='number' and not street)
            or (kind!='number' and 'street' in data)
            or (not address_search and set(data).intersection(('city','cityToken')))
            or (kind=='province' and 'province' in data)):
        return JsonResponse({'status':'invalid','results':[]},status=400)
    try:
        if not admit(request):
            raise Limited
        if kind=='province':
            return JsonResponse({'status':'ok','results':response_rows(province_suggestions(q))})
        params={'lang':lang,'limit':str(LIMIT),'format':'json','filter':'countrycode:'+country.lower()}
        if address_search:
            # Free-form address search is essential for building-number
            # results; type=street alone cannot return them. Avoid forcing
            # a city boundary or incomplete province on the first attempt.
            # House numbers are sent only in address lookups, never cached.
            place=trusted_place(data.get('cityToken',''),country,city,province)
            address_text=street+' '+q if kind=='number' else q
            params.update(text=', '.join((address_text,city)),limit=str(ADDRESS_LIMIT))
            rows=project(provider_results(params),country,kind,city,province,street=street,number=q)
            wants_number = kind=='street' and bool(typed_house_number(q))
            if not rows or (wants_number and not any(row['streetNumber'] for row in rows)):
                # One budgeted fallback: narrower place filter (only if
                # signed), or context including the province. Never retry
                # repeatedly and never accept a different known town.
                retry={**params}
                if place:
                    retry.update(text=address_text,filter=params['filter']+'|place:'+place)
                else:
                    retry['text']=', '.join(x for x in (address_text,city,province) if x)
                if kind=='street' and not any(ch.isdecimal() for ch in q):
                    retry['type']='street'
                if retry!=params:
                    try:
                        fallback=project(provider_results(retry),country,kind,city,province,
                                         bound=bool(place),street=street,number=q)
                        if fallback and (not rows or any(row['streetNumber'] for row in fallback)):
                            rows=fallback
                    except (Limited,Unavailable):
                        # Keep useful first-pass street results when the
                        # optional second provider request cannot run.
                        pass
        else:
            # City cache only: no user-specific addresses or house numbers.
            city_cache=caches['location_queries']
            key=key_for(country,lang,province.casefold(),q.casefold())
            rows=city_cache.get(key)
            if rows is None:
                params.update(text=', '.join(x for x in (q,province) if x),type='city')
                rows=project(provider_results(params),country,kind)
                if not rows:
                    alternative=transliteration(q,country)
                    retry_text=alternative if alternative and normalized(alternative)!=normalized(q) else q
                    if retry_text!=params['text']:
                        try:
                            rows=project(provider_results({**params,'text':retry_text}),country,kind)
                        except (Limited,Unavailable):
                            return JsonResponse({'status':'ok','results':[]})
                city_cache.set(key,rows,timeout=86400 if rows else 300)
        return JsonResponse({'status':'ok','results':response_rows(rows)})
    except Limited:
        return JsonResponse({'status':'limited','results':[]},status=429)
    except (Unavailable,DatabaseError):
        return JsonResponse({'status':'unavailable','results':[]},status=503)
