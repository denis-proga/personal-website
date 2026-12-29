"""Synthetic TMB/Geoapify responses; no actual keys or private addresses."""
from datetime import datetime
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import override_settings
from lessons.test_clients import TestCase
from lessons.models import BookingRules, CalendarSlot, RouteQuota, TravelPolicy, Notification
from lessons.schedule import MADRID, parse_start
from . import tmb_routing as tmb
from .models import Inquiry, Service
from .routing import UnknownRoute
from .test_routing import response

HOME=(41.50, 2.10)
TARGET=(41.52, 2.11)
WORK=(41.55, 2.15)
COLLEGE=(41.56, 2.16)


def building(point, **fields):
    return {'results':[{'lat':point[0],'lon':point[1],'country_code':'es',
        'street':'Synthetic Street','housenumber':'1','result_type':'building',
        'rank':{'confidence':.99,'confidence_building_level':.99,'match_type':'full_match'}, **fields}]}


def plan(params, seconds=3600, *, wait=0, wrong_time=False, modes=('WALK','RAIL','WALK')):
    target=datetime.strptime(params['date']+' '+params['time'], '%m-%d-%Y %I:%M%p').replace(tzinfo=MADRID)
    ms=round(target.timestamp()*1000)
    if params['arriveBy']=='true':
        start, end=ms-seconds*1000-wait*1000, ms-wait*1000
        if wrong_time: end=ms+1000
    else:
        start, end=ms+wait*1000, ms+(seconds+wait)*1000
        if wrong_time: start=ms-1000
    def point(text):
        lat,lon=map(float,text.split(',')); return {'lat':lat,'lon':lon}
    return {'requestParameters':{'app_key':'SECRET-ECHO'},'plan':{
        'from':point(params['fromPlace']),'to':point(params['toPlace']),
        'itineraries':[{'duration':seconds,'startTime':start,'endTime':end,'legs':[{'mode':m} for m in modes]}]},
        'debugOutput':{'timedOut':False}}


@override_settings(TRANSIT_ROUTE_PROVIDER='tmb', TMB_APP_ID='test-id', TMB_APP_KEY='test-secret',
                   GEOAPIFY_API_KEY='test-geo', TMB_ROUTE_DAY_LIMIT=50,TMB_ROUTE_MONTH_LIMIT=600)
class TMBRoutingTests(TestCase):
    def setUp(self):
        cache.clear()
        self.now=parse_start('2030-01-07 10:00')
        clock=patch('django.utils.timezone.now',side_effect=lambda:self.now)
        clock.start(); self.addCleanup(clock.stop)
        self.user=get_user_model().objects.create_user('lesson:tmb-client',email='client@example.test')
        self.client.force_login(self.user)
        cfg=TravelPolicy.objects.get(pk=1)
        cfg.enabled=True; cfg.home_address='Home Test 1, España'; cfg.work_address='Work Test 2, España'; cfg.college_address='College Test 3, España'; cfg.save()
        self.cfg=cfg
        BookingRules.objects.filter(pk=1).update(new_daily=100,new_active=100,all_new_daily=100,all_new_active=100)
        self.fields=dict(service=Service.objects.first().pk,mode='visit',name='PRIVATE NAME',
            email=self.user.email,details='PRIVATE TASK',language='es',preferred='2030-01-09 12:00',
            city='Sabadell',province='Barcelona',street='Calle Test',street_number='75',postal_code='08204',
            address_kind='apartment',floor='PRIVATE FLOOR',door='PRIVATE DOOR',address_extra='PRIVATE APARTMENT')
        self.addresses={cfg.home_address:HOME,cfg.work_address:WORK,cfg.college_address:COLLEGE,
            'Calle Test 75, 08204, Sabadell, Barcelona, España':TARGET}
        self.route=lambda p:plan(p, 4800, wait=600) if p['arriveBy']=='true' else plan(p,2100,wait=600)

    def send(self, **kw):
        return self.client.post('/api/it/request-v4/',dict(self.fields,request_key=uuid4()) | kw)

    def provider(self, url, *, params, **kwargs):
        self.assertTrue(all(getattr(block,'_from_testcase',False) for block in connection.atomic_blocks))
        self.assertFalse(kwargs['allow_redirects'])
        for private in ('PRIVATE NAME','PRIVATE TASK','PRIVATE FLOOR','PRIVATE DOOR','PRIVATE APARTMENT',self.user.email):
            self.assertNotIn(private,str(params))
        if url==tmb.GEOCODE_URL:
            self.assertEqual(params['apiKey'],'test-geo')
            self.assertEqual(params['filter'],'countrycode:es')
            if 'text' in params:
                return response(building(self.addresses[params['text']]))
            self.assertEqual({k:params[k] for k in ('housenumber','street','city','country','postcode')},
                dict(housenumber='75',street='Calle Test',city='Sabadell',country='Spain',postcode='08204'))
            return response(building(TARGET))
        self.assertEqual(url,tmb.PLAN_URL)
        self.assertEqual(params['app_key'],'test-secret')
        self.assertEqual(params['mode'],'TRANSIT,WALK')
        self.assertNotIn('text',params)
        return response(self.route(params))

    def test_both_legs_waiting_geocode_dedup_and_privacy(self):
        with patch.object(tmb.requests,'get',side_effect=self.provider) as api:
            result=self.send()
        self.assertEqual(result.status_code,201,result.content)
        self.assertEqual(result.json()['routingState'],'computed')
        slot=Inquiry.objects.get().slot
        self.assertEqual(slot.travel_pair,(105,60)) # arrival 90 minutes incl waiting; departure 45 incl waiting
        self.assertEqual(api.call_count,4)
        self.assertEqual(RouteQuota.objects.get(pk=1).day_used,4)
        calls=[c.kwargs['params'] for c in api.call_args_list if c.args==(tmb.PLAN_URL,)]
        self.assertEqual([p['arriveBy'] for p in calls],['true','false'])
        self.assertEqual([p['time'] for p in calls],['11:45am','02:00pm'])
        self.assertEqual(calls[0]['date'],'01-09-2030')
        self.assertEqual(calls[0]['fromPlace'],'41.5000000,2.1000000')
        self.assertEqual(calls[1]['toPlace'],calls[0]['fromPlace'])
        self.assertNotIn('test-secret',str(result.content))
        self.assertNotIn('SECRET-ECHO',str(result.content))
        with patch.object(tmb.requests,'get') as api:
            availability=self.client.get('/api/it/availability/',{'month':'2030-01','mode':'visit'}).json()
            self.assertEqual(availability['routingProvider'],'tmb')
            public=self.client.get('/api/it/schedule/').json()
            self.assertNotIn(self.cfg.home_address,str(public))
            self.assertNotIn('41.5000000',str(public))
            api.assert_not_called()

    def test_previous_and_next_location_five_max_requests(self):
        CalendarSlot.objects.create(start=parse_start('2030-01-09 07:30'),service='blocked',category='work',duration=60,open=False)
        CalendarSlot.objects.create(start=parse_start('2030-01-09 17:00'),service='blocked',category='college',duration=60,open=False)
        with patch.object(tmb.requests,'get',side_effect=self.provider) as api:
            result=self.send()
        self.assertEqual(result.status_code,201,result.content)
        legs=[c.kwargs['params'] for c in api.call_args_list if c.args==(tmb.PLAN_URL,)]
        self.assertEqual(api.call_count,5)
        self.assertEqual(legs[0]['fromPlace'],'41.5500000,2.1500000')
        self.assertEqual(legs[1]['toPlace'],'41.5600000,2.1600000')
        self.assertEqual(RouteQuota.objects.get(pk=1).month_used,5)

    def test_boundary_including_wait_and_over_limit(self):
        self.route=lambda p:plan(p, 9600, wait=301)
        with patch.object(tmb.requests,'get',side_effect=self.provider) as api:
            result=self.send()
        self.assertEqual(result.status_code,409,result.content)
        self.assertEqual(result.json()['errors']['preferred'],'routeTooFar')
        self.assertEqual(api.call_count,3)
        self.assertFalse(Inquiry.objects.exists()); self.assertFalse(Notification.objects.exists())
        self.route=lambda p:plan(p,9600,wait=300)
        with patch.object(tmb.requests,'get',side_effect=self.provider):
            result=self.send()
        self.assertEqual(result.status_code,201,result.content)
        self.assertEqual(Inquiry.objects.get().slot.travel_pair,(180,180))

    def test_client_building_by_fields_and_same_name_in_other_province(self):
        # Real shape of the provider answer: exact building, neutral free text.
        def answer(**row):
            def reply(url,**kw):
                if url==tmb.GEOCODE_URL and 'text' not in kw['params']:
                    return response(building(TARGET,**row))
                return self.provider(url,**kw)
            return reply
        with patch.object(tmb.requests,'get',side_effect=answer(county='Barcelona',housenumber='75-77')):
            self.assertEqual(self.send().json()['routingState'],'computed')
        with patch.object(tmb.requests,'get',side_effect=answer(county='Zaragoza')):
            self.assertEqual(self.send(preferred='2030-01-10 12:00').json()['routingState'],'fallback')
        low={'confidence':.72,'confidence_building_level':1,'match_type':'full_match'}
        with patch.object(tmb.requests,'get',side_effect=answer(county='Barcelona',rank=low)):
            self.assertEqual(self.send(preferred='2030-01-11 12:00').json()['routingState'],'fallback')

    def test_unverified_building_fallback_and_no_repeat(self):
        def unverified(url,**kw):
            if url==tmb.GEOCODE_URL and 'Home' in kw['params'].get('text',''):
                return response(building(HOME,result_type='street'))
            return self.provider(url,**kw)
        with patch.object(tmb.requests,'get',side_effect=unverified) as api:
            result=self.send()
        self.assertEqual(result.status_code,201,result.content)
        self.assertEqual(result.json()['routingState'],'fallback')
        self.assertEqual(Inquiry.objects.get().slot.travel_pair,(90,90))
        self.assertEqual(api.call_count,2)
        self.assertEqual(RouteQuota.objects.get(pk=1).month_used,2)

    def test_unknown_first_leg_known_far_second_rejected(self):
        self.route=lambda p: {'error':{'noPath':True}} if p['arriveBy']=='true' else plan(p,9901)
        with patch.object(tmb.requests,'get',side_effect=self.provider):
            result=self.send()
        self.assertEqual(result.status_code,409,result.content)
        self.assertEqual(result.json()['errors']['preferred'],'routeTooFar')
        self.assertFalse(Inquiry.objects.exists())

    def test_quota_and_missing_key_no_unlimited_attempts(self):
        with override_settings(TMB_ROUTE_DAY_LIMIT=1):
            with patch.object(tmb.requests,'get',side_effect=self.provider) as api:
                result=self.send()
            self.assertEqual(api.call_count,1)
        self.assertEqual(result.json()['routingState'],'fallback')
        self.assertEqual(RouteQuota.objects.get(pk=1).day_used,1)
        with override_settings(TMB_APP_KEY=''):
            with patch.object(tmb.requests,'get') as api:
                result=self.send(preferred='2030-01-10 12:00')
                api.assert_not_called()
        self.assertEqual(result.json()['routingState'],'fallback')

    def test_owner_coordinates_and_wrong_time_or_car_fallback(self):
        self.cfg.home_address='geo:41.50,2.10'; self.cfg.save()
        self.route=lambda p:plan(p, 3600, wrong_time=True) if p['arriveBy']=='true' else plan(p,3600,modes=('CAR',))
        with patch.object(tmb.requests,'get',side_effect=self.provider) as api:
            result=self.send()
        self.assertEqual(api.call_count,3)
        self.assertEqual(result.json()['routingState'],'fallback')
        self.assertEqual(Inquiry.objects.get().slot.travel_pair,(90,90))

    def test_no_call_on_online_or_disabled(self):
        with patch.object(tmb.requests,'get') as api:
            self.assertEqual(self.send(mode='advice',consultation_mode='online').status_code,201)
            self.cfg.enabled=False; self.cfg.save()
            self.assertEqual(self.send(preferred='2030-01-10 12:00').status_code,201)
            api.assert_not_called()

    def test_ambiguous_building_and_best_itinerary(self):
        data=building(HOME)
        data['results']+=building(WORK)['results']
        with self.assertRaises(UnknownRoute): tmb.geocoded(data)
        params={'date':'01-09-2030','time':'12:00pm','arriveBy':'true','fromPlace':'41.5,2.1','toPlace':'41.52,2.11'}
        data=plan(params,3600,wait=600)
        data['plan']['itineraries']+=plan(params,3500,wait=100)['plan']['itineraries']
        self.assertEqual(tmb.elapsed(data,HOME,TARGET,parse_start('2030-01-09 12:00'),True),3600)

    def test_body_cap_and_deadline(self):
        planner=tmb.TMBPlanner(self.user.email)
        with patch.object(tmb.requests,'get',return_value=response({'data':'x'*(tmb.MAX_GEOCODE_RESPONSE+1)})) as api:
            with self.assertRaises(UnknownRoute): planner.point(self.cfg.home_address)
        self.assertEqual(api.call_count,1)
        with patch.object(tmb.requests,'get') as api:
            planner.deadline=0
            with self.assertRaises(UnknownRoute): planner.point('Other place')
            api.assert_not_called()
