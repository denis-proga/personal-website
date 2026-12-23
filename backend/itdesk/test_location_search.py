from datetime import datetime, timedelta, timezone
from unittest.mock import patch, Mock

from django.core.cache import caches
from django.test import TestCase, Client, override_settings
from django.utils import timezone as dj_timezone

from . import location_search as geo
from .models import LocationBudget


def city(name='Sabadell', country='es', **extra):
    return {'country_code':country,'result_type':'city','name':name,'city':name,
        'county':'Vallès Occidental','state':'Cataluña','state_district':'Provincia de Barcelona',
        'place_id':'abc123','datasource':{'attribution':'© OpenStreetMap contributors'},
        'lat':41.5,'lon':2.1, **extra}


def street(name='Rambla', town='Sabadell', **extra):
    return {**city(town), 'result_type':'street','street':name,'housenumber':'999',**extra}


@override_settings(GEOAPIFY_API_KEY='synthetic-key',LOCATION_DAILY_LIMIT=1000)
class LocationSearchTests(TestCase):
    def setUp(self):
        for alias in ('location_queries','location_limits'):
            caches[alias].clear()
            self.addCleanup(caches[alias].clear)

    def call(self,kind='city',country='ES',q='Saba',lang='es',scope='it',**extra):
        return self.client.post(f'/api/{scope}/location-search/',
            dict(kind=kind,country=country,q=q,lang=lang,**extra))

    def used(self):
        return LocationBudget.objects.get(pk=1).daily_used

    @override_settings(GEOAPIFY_API_KEY='')
    def test_disabled_old_client(self):
        with patch.object(geo,'fetch_payload') as fetch:
            self.assertEqual(self.call().status_code,503)
            self.assertEqual(self.client.get('/api/it/').json()['locationSearchVersion'],0)
            self.assertEqual(self.client.get('/api/it/cabinet/').json()['locationSearchVersion'],0)
            fetch.assert_not_called()
        self.assertEqual(self.used(),0)

    def test_catalog_flag_and_six_country_filter(self):
        self.assertEqual(self.client.get('/api/it/').json()['locationSearchVersion'],2)
        self.assertEqual(self.client.get('/api/it/cabinet/').json()['locationSearchVersion'],2)
        cases=(('ES','Saba','Sabadell','es'),('UA','Cherk','Черкаси','uk'),('RU','Mosc','Москва','ru'),
               ('DE','Mün','München','de'),('GB','Lon','London','en'),('US','New','New York','en'))
        with patch.object(geo,'take_credit',return_value=True),patch.object(geo,'admit',return_value=True):
            for code,q,name,lang in cases:
                with self.subTest(country=code),patch.object(geo,'fetch_payload',return_value=[city(name,code.lower())]) as fetch:
                    r=self.call(country=code,q=q,lang=lang)
                    self.assertEqual(r.status_code,200)
                    self.assertEqual(r.json()['results'][0]['name'],name)
                    self.assertEqual(fetch.call_args.args[0],dict(text=q,type='city',lang=lang,limit='5',format='json',filter='countrycode:'+code.lower()))
                    self.assertNotIn('lat',r.json()['results'][0])
                    self.assertNotIn('synthetic-key',r.content.decode())

    def test_transliteration_cache_and_no_secrets(self):
        with patch.object(geo,'fetch_payload',side_effect=[[],[city('Черкаси','ua')]]) as fetch:
            r=self.call(country='UA',q='Cherkasy',lang='uk')
            self.assertEqual(r.json()['results'][0]['name'],'Черкаси')
            self.assertEqual(fetch.call_args_list[1].args[0]['text'],'черкаси')
            again=self.call(country='UA',q='Cherkasy',lang='uk')
            self.assertEqual(again.status_code,200)
            self.assertEqual(fetch.call_count,2)
            self.assertEqual(self.used(),2)
            self.assertIn('no-store',r['Cache-Control'])

    def test_one_transliteration_fallback(self):
        with patch.object(geo,'fetch_payload',return_value=[]) as fetch:
            self.assertEqual(self.call(country='UA',q='Cherkasy',lang='uk').json()['results'],[])
            self.assertEqual(fetch.call_count,2)

    def test_street_restricted_signed_selection(self):
        with patch.object(geo,'fetch_payload',side_effect=[[city()],[street(),street('Rambla','Barcelona'),street('Other',country_code='us')]]) as fetch:
            selected=self.call().json()['results'][0]
            self.assertEqual(selected['province'],'Barcelona')
            r=self.call(kind='street',q='Ramb',city='Sabadell',province='Barcelona',cityToken=selected['cityToken'])
            self.assertEqual([x['name'] for x in r.json()['results']],['Rambla'])
            self.assertEqual(fetch.call_args.args[0]['filter'],'countrycode:es')
            self.assertEqual(fetch.call_args.args[0]['text'],'Ramb, Sabadell')
            self.assertNotIn('type',fetch.call_args.args[0])
            self.assertEqual(r.json()['results'][0]['streetNumber'],'')
            self.assertEqual(r.json()['results'][0]['postalCode'],'')
            self.assertEqual(self.used(),2)

    def test_invalid_token_falls_back_to_strict_city_and_province(self):
        with patch.object(geo,'fetch_payload',return_value=[street(),street('Other','Barcelona'),street('Second',state_district='Madrid')]) as fetch:
            r=self.call(kind='street',q='Ramb',city='Sabadell',province='Barcelona',cityToken='untrusted|countrycode:us')
            self.assertEqual([x['name'] for x in r.json()['results']],['Rambla'])
            self.assertEqual(fetch.call_args.args[0]['filter'],'countrycode:es')

    def test_wrong_country_type_or_invalid_rows_discarded(self):
        rows=[city('Wrong','us'),city('Wrong2',result_type='street'),None,city('Sabadell'),city('Sabadell')]
        with patch.object(geo,'fetch_payload',return_value=rows):
            self.assertEqual([x['name'] for x in self.call().json()['results']],['Sabadell'])

    def test_no_guessing_province_from_comarca(self):
        self.assertEqual(geo.province_name(city(state_district='',county='Vallès Occidental')), '')
        self.assertEqual(geo.province_name(city(state_district='',county='Provincia de Barcelona')), 'Barcelona')
        self.assertEqual(geo.province_name(city(state_district='',county='',state='Comunidad de Madrid')), 'Madrid')

    @override_settings(LOCATION_DAILY_LIMIT=1)
    def test_budget_counts_attempts_and_cache_remains_usable(self):
        with patch.object(geo,'fetch_payload',return_value=[city()]) as fetch:
            self.assertEqual(self.call().status_code,200)
            self.assertEqual(self.call(q='Barc').status_code,429)
            self.assertEqual(self.call().status_code,200)
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(self.used(),1)

    def test_burst_and_daily_reset(self):
        now=datetime(2030,1,1,12,tzinfo=timezone.utc)
        with patch.object(dj_timezone,'now',return_value=now):
            self.assertTrue(geo.take_credit())
            self.assertTrue(geo.take_credit())
            self.assertFalse(geo.take_credit())
        with patch.object(dj_timezone,'now',return_value=now+timedelta(seconds=1)):
            self.assertTrue(geo.take_credit())
        self.assertEqual(self.used(),3)
        with patch.object(dj_timezone,'now',return_value=now+timedelta(days=1)):
            self.assertTrue(geo.take_credit())
        self.assertEqual(self.used(),1)

    def test_provider_failure_breaker_counts_uncertain_request(self):
        with patch.object(geo,'fetch_payload',side_effect=geo.Unavailable) as fetch:
            r=self.call()
            self.assertEqual(r.status_code,503)
            self.assertEqual(self.call(q='Barc').status_code,503)
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(self.used(),1)

    def test_streets_never_cached(self):
        with patch.object(geo,'fetch_payload',return_value=[street()]) as fetch:
            for _ in range(2):
                self.assertEqual(self.call(kind='street',q='Ramb',city='Sabadell',province='Barcelona').status_code,200)
            self.assertEqual(fetch.call_count,2)

    def test_invalid_requests_never_touch_provider(self):
        invalid=[{'q':'Sa'},{'q':'me@example.com'},{'q':'x'*130},{'country':'FR'},
            {'lang':'fr'},{'kind':'address'},{'kind':'street','country':'UA','city':'Kyiv'},
            {'kind':'street','scope':'lessons','city':'Sabadell'},{'phone':'123456789'},
            {'city':'Sabadell'},{'q':['abc','def']},{'country':'ES|countrycode:us'}]
        with patch.object(geo,'fetch_payload') as fetch:
            for args in invalid:
                with self.subTest(args=args):self.assertEqual(self.call(**args).status_code,400)
            self.assertEqual(self.client.get('/api/it/location-search/').status_code,405)
            fetch.assert_not_called()
        self.assertEqual(self.used(),0)

    def test_real_csrf_guard(self):
        c=Client(enforce_csrf_checks=True)
        payload=dict(q='Saba',country='ES',lang='es',kind='city')
        with patch.object(geo,'fetch_payload',return_value=[city()]) as fetch:
            self.assertEqual(c.post('/api/it/location-search/',payload).status_code,403)
            csrf=c.get('/api/it/').json()['csrf']
            self.assertEqual(c.post('/api/it/location-search/',payload,HTTP_X_CSRFTOKEN=csrf).status_code,200)
            fetch.assert_called_once()

    def test_rate_limit_before_provider(self):
        with patch.object(geo,'admit',return_value=False),patch.object(geo,'fetch_payload') as fetch:
            self.assertEqual(self.call().status_code,429)
            fetch.assert_not_called()

    def test_bounded_transport_response_no_redirects(self):
        response=Mock(status_code=200)
        response.__enter__=Mock(return_value=response)
        response.__exit__=Mock(return_value=False)
        response.iter_content.return_value=[b'{"results":[]}']
        with patch.object(geo.requests,'get',return_value=response) as get:
            self.assertEqual(geo.fetch_payload({'text':'Saba'}),[])
            kwargs=get.call_args.kwargs
            self.assertEqual(get.call_args.args[0],geo.PROVIDER)
            self.assertFalse(kwargs['allow_redirects'])
            self.assertEqual(kwargs['timeout'],(1.5,2.5))
            self.assertEqual(kwargs['params']['apiKey'],'synthetic-key')
            response.iter_content.return_value=[b'x'*(geo.MAX_BYTES+1)]
            with self.assertRaises(geo.Unavailable):geo.fetch_payload({})

    def test_provinces_use_local_list_and_aliases_without_credit(self):
        with patch.object(geo,'fetch_payload') as fetch:
            self.assertEqual(self.call(kind='province',q='Barc').json()['results'][0]['name'],'Barcelona')
            self.assertEqual(self.call(kind='province',q='Geron').json()['results'][0]['name'],'Girona')
            self.assertEqual(self.call(kind='province',q='ALMER').json()['results'][0]['name'],'Almería')
            self.assertEqual(self.call(kind='province',q='Barc',country='US').status_code,400)
            fetch.assert_not_called()
        self.assertEqual(self.used(),0)

    def test_building_and_amenity_project_only_address_components(self):
        building=street('Carrer de Prova',result_type='building',housenumber='75',
            postcode='08201',city='',municipality='Sabadell',state_district='',county='Vallès Occidental')
        rows=[building,dict(building,housenumber='76'),dict(building,municipality='Barcelona'),
              dict(building,country_code='us'),dict(building,state_district='Madrid'),
              dict(building,result_type='amenity',name='Private business',housenumber='75'),
              dict(building,result_type='amenity',housenumber=''),street('Carrer de Prova',postcode='08204')]
        with patch.object(geo,'fetch_payload',return_value=rows) as fetch:
            response=self.call(kind='street',q='Prova 75',city='Sabadell',province='Barcelona')
            self.assertEqual(response.status_code,200)
            result=response.json()['results']
            self.assertEqual([r['streetNumber'] for r in result],['75',''])
            self.assertEqual(result[0]['name'],'Carrer de Prova')
            self.assertEqual(result[0]['postalCode'],'08201')
            self.assertEqual(result[0]['city'],'Sabadell')
            self.assertEqual(result[0]['province'],'')
            self.assertEqual(result[-1]['postalCode'],'')
            self.assertNotIn('lat',result[0])
            self.assertNotIn('type',fetch.call_args.args[0])
            self.assertNotIn(b'Private business',response.content)

    def test_full_address_retry_after_street_only(self):
        fallback=street('Carrer de Prova',result_type='building',housenumber='75',postcode='08201')
        with patch.object(geo,'fetch_payload',side_effect=[[street('Carrer de Prova')],[fallback]]) as fetch:
            r=self.call(kind='street',q='Prova 75',city='Sabadell',province='Barcelona')
            self.assertEqual(r.json()['results'][0]['streetNumber'],'75')
            self.assertEqual(fetch.call_count,2)
            self.assertEqual(self.used(),2)

    def test_signed_place_retry_and_incomplete_city(self):
        actual=street('Carrer de Prova',city='',municipality='',state_district='',county='')
        with patch.object(geo,'fetch_payload',side_effect=[[city()],[],[actual,dict(actual,city='Barcelona')]]) as fetch:
            selected=self.call().json()['results'][0]
            # Make the quota tick explicit rather than waiting one second.
            LocationBudget.objects.update(burst_started=None,burst_used=0)
            r=self.call(kind='street',q='Prov',city='Sabadell',province='Barcelona',cityToken=selected['cityToken'])
            self.assertEqual([x['name'] for x in r.json()['results']],['Carrer de Prova'])
            self.assertEqual(fetch.call_args_list[-1].args[0]['filter'],'countrycode:es|place:abc123')
            self.assertEqual(fetch.call_args_list[-1].args[0]['type'],'street')

    def test_number_lookup_preserves_city_street_and_postcode(self):
        building=street('Carrer de Prova',result_type='building',housenumber='75',postcode='08201')
        rows=[building,dict(building,street='Carrer de Other'),dict(building,housenumber='85'),
              dict(building,housenumber='75 A'),dict(building,city='Other city')]
        with patch.object(geo,'fetch_payload',return_value=rows) as fetch:
            r=self.call(kind='number',q='7',street='Prova',city='Sabadell',province='Barcelona')
            self.assertEqual(r.status_code,200)
            self.assertEqual([x['name'] for x in r.json()['results']],['75','75 A'])
            self.assertEqual(r.json()['results'][0]['street'],'Carrer de Prova')
            self.assertEqual(fetch.call_args.args[0]['text'],'Prova 7, Sabadell')
            self.assertEqual(fetch.call_count,1)
            self.assertNotIn('type',fetch.call_args.args[0])

    def test_invalid_number_cannot_send_contact_or_flat(self):
        with patch.object(geo,'fetch_payload') as fetch:
            for q in ['123456789','12; 3','7@example.invalid','1'*100,'12 piso 3']:
                self.assertEqual(self.call(kind='number',q=q,street='Prova',city='Sabadell').status_code,400)
            self.assertEqual(self.call(kind='number',q='7',city='Sabadell').status_code,400)
            self.assertEqual(self.call(kind='number',q='7',street='Prova',city='Sabadell',scope='lessons').status_code,400)
            fetch.assert_not_called()
        self.assertEqual(self.used(),0)
