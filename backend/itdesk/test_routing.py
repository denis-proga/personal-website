"""Synthetic Google responses only; no external traffic or actual addresses."""
from datetime import timedelta
import json
from unittest.mock import patch, MagicMock
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import override_settings
from django.urls import reverse
from lessons.test_clients import TestCase, Client
from lessons.models import CalendarSlot, CalendarUnit, BookingRules, TravelPolicy, RouteQuota, Notification
from lessons.schedule import parse_start
from .models import Inquiry, Service
from . import routing


def google(seconds='1200s', *, partial=False, kind='street_address'):
    geo={'geocoderStatus':{},'placeId':'synthetic','type':[kind],'partialMatch':partial}
    return {'routes':[{'duration':seconds}], 'geocodingResults':{'origin':geo,'destination':geo}}


def response(payload, status=200):
    result=MagicMock()
    result.__enter__.return_value=result
    result.status_code=status
    result.iter_content.return_value=[json.dumps(payload).encode()]
    return result


@override_settings(GOOGLE_ROUTES_API_KEY='test-key')
class TransitRoutingTests(TestCase):
    def setUp(self):
        cache.clear()
        self.now=parse_start('2030-01-07 10:00')
        self.clock=patch('django.utils.timezone.now',side_effect=lambda:self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.user=get_user_model().objects.create_user('lesson:routing',email='a.b+client@gmail.com')
        self.client.force_login(self.user)
        self.cfg=TravelPolicy.objects.get(pk=1)
        self.cfg.enabled=True
        self.cfg.home_address='Casa Test 1, Ciudad Test, España'
        self.cfg.work_address='Trabajo Test 2, Ciudad Test, España'
        self.cfg.college_address='Colegio Test 3, Ciudad Test, España'
        self.cfg.save()
        BookingRules.objects.filter(pk=1).update(new_daily=100,new_active=100,all_new_daily=100,all_new_active=100)
        self.fields=dict(service=Service.objects.first().pk,mode='visit',name='Private Test',
            email=self.user.email,details='PRIVATE TASK',language='en',preferred='2030-01-09 12:00',
            city='Sabadell',province='Barcelona',street='Calle Test',street_number='75',postal_code='08204',
            address_kind='apartment',floor='PRIVATE FLOOR',door='PRIVATE DOOR',address_extra='PRIVATE APARTMENT')

    def send(self, **kw):
        return self.client.post('/api/it/request-v4/',dict(self.fields,request_key=uuid4()) | kw)

    def slot(self, at, **fields):
        return CalendarSlot.objects.create(start=parse_start(at),service='blocked',open=False,**fields)

    def test_exact_boundary_and_private_provider_request(self):
        with patch.object(routing.requests,'post',side_effect=[response(google('9900s')),response(google('2401s'))]) as api:
            r=self.send()
        self.assertEqual(r.status_code,201,r.content)
        i=Inquiry.objects.get(ref=r.json()['reference'])
        self.assertEqual(i.slot.travel_pair,(180,60))
        self.assertEqual(i.slot.routing_state,'computed')
        self.assertEqual(api.call_count,2)
        incoming,outgoing=api.call_args_list
        self.assertEqual(incoming.args,(routing.URL,))
        self.assertEqual(incoming.kwargs['json']['travelMode'],'TRANSIT')
        self.assertEqual(incoming.kwargs['json']['origin']['address'],self.cfg.home_address)
        self.assertEqual(outgoing.kwargs['json']['destination']['address'],self.cfg.home_address)
        self.assertIn('arrivalTime',incoming.kwargs['json'])
        self.assertIn('departureTime',outgoing.kwargs['json'])
        self.assertEqual(incoming.kwargs['json']['destination']['address'],'Calle Test 75, 08204, Sabadell, Barcelona, España')
        self.assertFalse(incoming.kwargs['allow_redirects'])
        for call in api.call_args_list:
            body=str(call.kwargs['json'])
            for private in ('PRIVATE FLOOR','PRIVATE DOOR','PRIVATE TASK','PRIVATE APARTMENT',self.user.email):
                self.assertNotIn(private,body)
        self.assertEqual(RouteQuota.objects.get(pk=1).month_used,2)
        # Replayed successful request consumes no provider quota or extra slots.
        with patch.object(routing.requests,'post') as api:
            result=self.client.post('/api/it/request-v4/',dict(self.fields,request_key=i.request_key))
            self.assertEqual(result.status_code,200)
            api.assert_not_called()
        public=self.client.get('/api/it/schedule/').json()
        self.assertNotIn(self.cfg.home_address,str(public))
        self.assertNotIn('Calle Test',str(public))
        self.assertNotIn('routingState',str(public))
        self.assertIn([540,900],public['days'][2]['busy']) # 09:00–15:00

    def test_over_limit_no_reservation_or_message(self):
        with patch.object(routing.requests,'post',return_value=response(google('9900.01s'))) as api:
            result=self.send()
        self.assertEqual(result.status_code,409)
        self.assertEqual(result.json()['errors']['preferred'],'routeTooFar')
        self.assertEqual(api.call_count,1)
        self.assertFalse(Inquiry.objects.exists())
        self.assertFalse(CalendarSlot.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_fallback_partial_invalid_and_failed_provider(self):
        with patch.object(routing.requests,'post',side_effect=[response(google('12000s',partial=True)),response({},503)]):
            r=self.send()
        self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(r.json()['routingState'],'fallback')
        self.assertEqual(Inquiry.objects.get().slot.travel_pair,(90,90))
        self.assertEqual(RouteQuota.objects.get(pk=1).month_used,2)
        item=self.client.get('/api/it/cabinet/').json()['items'][0]
        self.assertTrue(item['routeCheckPending'])

    def test_quota_is_durable_and_disabled_or_online_does_not_spend(self):
        with override_settings(GOOGLE_ROUTES_DAY_LIMIT=1):
            with patch.object(routing.requests,'post',return_value=response(google())) as api:
                r=self.send()
                self.assertEqual(api.call_count,1)
            self.assertEqual(r.status_code,201)
            self.assertEqual(r.json()['routingState'],'fallback')
        quota=RouteQuota.objects.get(pk=1)
        self.assertEqual((quota.day_used,quota.month_used),(1,1))
        self.assertNotIn(self.user.email,str(quota.clients))
        with patch.object(routing.requests,'post') as api:
            self.assertEqual(self.send(mode='advice',consultation_mode='online',preferred='2030-01-10 12:00').status_code,201)
            self.cfg.enabled=False
            self.cfg.save()
            self.assertEqual(self.send(preferred='2030-01-11 12:00').status_code,201)
            api.assert_not_called()

    def test_direct_neighbors_and_preserve_existing_manual_buffers(self):
        self.slot('2030-01-09 07:30',duration=60,category='work',travel_minutes=30)
        self.slot('2030-01-09 17:00',duration=60,category='college',travel_minutes=60)
        result=[response(google(s)) for s in ('4500s','2700s')]
        with patch.object(routing.requests,'post',side_effect=result) as api:
            r=self.send()
        self.assertEqual(r.status_code,201,r.content)
        i=Inquiry.objects.get()
        self.assertEqual(i.slot.travel_pair,(90,60))
        self.assertEqual(api.call_count,2)
        self.assertEqual(api.call_args_list[0].kwargs['json']['origin']['address'],self.cfg.work_address)
        self.assertEqual(api.call_args_list[1].kwargs['json']['destination']['address'],self.cfg.college_address)
        self.assertEqual(CalendarSlot.objects.get(category='work').travel_pair,(30,30))
        self.assertEqual(CalendarSlot.objects.get(category='college').travel_pair,(60,60))

    def test_changed_schedule_rejected_without_overlapping_reservation(self):
        calls=[]
        def changed(*args,**kw):
            self.assertTrue(all(getattr(block,'_from_testcase',False) for block in connection.atomic_blocks))
            if not calls:
                self.slot('2030-01-09 09:00',duration=60,category='work')
            calls.append(1)
            return response(google())
        with patch.object(routing.requests,'post',side_effect=changed):
            r=self.send()
        self.assertEqual(r.status_code,409,r.content)
        self.assertEqual(r.json()['errors']['preferred'],'routeTimeUnavailable')
        self.assertEqual(CalendarSlot.objects.count(),1)
        self.assertFalse(Inquiry.objects.exists())

    def test_failed_transfer_preserves_original_reservation(self):
        with patch.object(routing.requests,'post',return_value=response(google('2700s'))):
            self.assertEqual(self.send().status_code,201)
        i=Inquiry.objects.get()
        old=i.slot.start
        data=dict(expectedStart=old.isoformat(),expectedDuration=i.slot.duration,preferred='2030-01-11 12:00')
        url=f'/api/it/move/{i.ref}/'
        with patch.object(routing.requests,'post',return_value=response(google('9999s'))):
            r=self.client.post(url,data)
        self.assertEqual(r.status_code,409,r.content)
        self.assertEqual(r.json()['code'],'routeTooFar')
        i.refresh_from_db()
        self.assertEqual(i.slot.start,old)
        self.assertEqual(i.slot.travel_pair,(60,60))
        self.assertTrue(CalendarUnit.objects.filter(instant=old).exists())
        with patch.object(routing.requests,'post',return_value=response(google('9060s'))):
            r=self.client.post(url,data)
        self.assertEqual(r.status_code,200,r.content)
        i.refresh_from_db()
        self.assertEqual(i.slot.start,parse_start(data['preferred']))
        self.assertEqual(i.slot.travel_pair,(180,180))
        self.assertFalse(CalendarUnit.objects.filter(instant=old).exists())

    def test_availability_and_guest_do_not_call_provider(self):
        with patch.object(routing.requests,'post') as api:
            result=self.client.get('/api/it/availability/',{'month':'2030-01','mode':'visit'}).json()
            self.assertTrue(result['routing'])
            # Home is another place: at least 15 minutes are always needed.
            self.assertNotIn('06:00',result['days']['2030-01-09'])
            self.assertIn('06:15',result['days']['2030-01-09'])
            self.assertEqual(Client().post('/api/it/request-v4/',self.fields).status_code,401)
            api.assert_not_called()

    def test_owner_only_settings_and_manual_reserve(self):
        admin=get_user_model().objects.create_superuser('owner','owner@example.test','test')
        staff=get_user_model().objects.create_user('staff',is_staff=True)
        client=Client()
        url=reverse('admin:lessons_travelpolicy_change',args=[1])
        client.force_login(staff)
        self.assertEqual(client.get(url).status_code,403)
        client.force_login(admin)
        self.assertContains(client.get(url),self.cfg.home_address)
        with patch.object(routing.requests,'post',return_value=response(google('2700s'))):
            self.assertEqual(self.send().status_code,201)
        slot=Inquiry.objects.get().slot
        url=reverse('admin:lessons_calendarslot_change',args=[slot.pk])
        r=client.post(url,{'duration':slot.duration,'travel_before_minutes':90,'travel_after_minutes':75,
                           'admin_label':'','_save':'Save'})
        self.assertEqual(r.status_code,302,r.content[:300])
        slot.refresh_from_db()
        self.assertEqual(slot.travel_pair,(90,75))
        self.assertEqual(slot.routing_state,'manual')

    def test_schedule_and_policy_changes_require_review_without_rebooking(self):
        with patch.object(routing.requests,'post',return_value=response(google('2700s'))):
            self.assertEqual(self.send().status_code,201)
        slot=Inquiry.objects.get().slot
        self.assertEqual(slot.routing_state,'computed')
        before=slot.travel_pair
        with patch.object(routing.requests,'post') as api:
            slot.duration+=15
            slot.save(update_fields=['duration'])
            slot.refresh_from_db()
            self.assertEqual(slot.routing_state,'fallback')
            self.assertEqual(slot.travel_pair,before)
            # A changed neighbor and changed owner address are similarly flagged.
            CalendarSlot.objects.filter(pk=slot.pk).update(routing_state='computed')
            neighbor=self.slot('2030-01-09 16:00',duration=60,category='work')
            slot.refresh_from_db()
            self.assertEqual(slot.routing_state,'fallback')
            CalendarSlot.objects.filter(pk=slot.pk).update(routing_state='computed')
            neighbor.delete()
            slot.refresh_from_db()
            self.assertEqual(slot.routing_state,'fallback')
            CalendarSlot.objects.filter(pk=slot.pk).update(routing_state='computed')
            self.cfg.work_address='New synthetic workplace'
            self.cfg.save()
            slot.refresh_from_db()
            self.assertEqual(slot.routing_state,'fallback')
            # Not calculated yet: only a longer, never a shorter reserve.
            self.assertEqual(slot.travel_pair,(before[0],90))
            self.assertEqual(Inquiry.objects.get().status,'confirmed')
            api.assert_not_called()

    def test_known_long_leg_rejected_even_if_other_leg_failed(self):
        with patch.object(routing.requests,'post',side_effect=[response({},503),response(google('9901s'))]):
            result=self.send()
        self.assertEqual(result.status_code,409)
        self.assertEqual(result.json()['errors']['preferred'],'routeTooFar')
        self.assertFalse(Inquiry.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_direct_neighbor_over_limit_and_insufficient_reserve(self):
        self.slot('2030-01-09 07:30',duration=60,category='work')
        # Direct travel from work exceeds the limit, regardless of home.
        with patch.object(routing.requests,'post',return_value=response(google('9901s'))):
            r=self.send()
        self.assertEqual(r.json()['errors']['preferred'],'routeTooFar')
        # The date is provisionally available; the actual reserve is not.
        with patch.object(routing.requests,'post',return_value=response(google('5400s'))):
            r=self.send(preferred='2030-01-09 09:30')
        self.assertEqual(r.json()['errors']['preferred'],'routeTimeUnavailable')
        self.assertEqual(CalendarSlot.objects.count(),1)
        self.assertFalse(Inquiry.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_missing_key_fallback_and_durable_client_ceiling(self):
        with override_settings(GOOGLE_ROUTES_API_KEY=''):
            with patch.object(routing.requests,'post') as api:
                r=self.send()
            self.assertEqual(r.status_code,201)
            self.assertEqual(r.json()['routingState'],'fallback')
            self.assertEqual(RouteQuota.objects.get(pk=1).month_used,0)
            api.assert_not_called()
        for _ in range(routing.MAX_CLIENT_DAY):
            self.assertTrue(routing.take_credit('a.b+client@gmail.com'))
        self.assertFalse(routing.take_credit('ab+another@gmail.com'))
        self.assertTrue(routing.take_credit('another@example.test'))
        row=RouteQuota.objects.get(pk=1)
        self.assertEqual(row.day_used,routing.MAX_CLIENT_DAY+1)
        self.assertEqual(row.month_used,row.day_used)


    def test_three_hour_total_boundary_both_directions(self):
        for seconds in ('9900.000000001s', '10800s'):
            with self.subTest(seconds=seconds):
                with patch.object(routing.requests,'post',side_effect=[
                        response(google('9900s')),response(google(seconds))]):
                    result=self.send()
                self.assertEqual(result.status_code,409)
                self.assertEqual(result.json()['errors']['preferred'],'routeTooFar')
                self.assertFalse(Inquiry.objects.exists())
                self.assertFalse(CalendarSlot.objects.exists())
                self.assertFalse(Notification.objects.exists())
        with patch.object(routing.requests,'post',return_value=response(google('9900s'))):
            result=self.send()
        self.assertEqual(result.status_code,201,result.content)
        slot=Inquiry.objects.get().slot
        self.assertEqual(slot.travel_pair,(180,180))
        self.assertEqual(slot.routing_state,'computed')
        self.assertIn([540,1020],self.client.get('/api/it/schedule/').json()['days'][2]['busy'])


    def test_previous_client_and_private_destination_instead_of_home(self):
        # The first visit is at a different address; the following personal
        # event has an explicit, private location. A fictitious home leg
        # would exceed the limit, but the two real legs are short.
        with patch.object(routing.requests,'post',return_value=response(google('1200s'))):
            self.assertEqual(self.send(preferred='2030-01-09 08:00',street='Previous Test Street').status_code,201)
        first=Inquiry.objects.get()
        personal='Personal Test Place 99, Synthetic City, España'
        self.slot('2030-01-09 17:00',duration=60,category='private',route_address=personal)
        def direct_only(url, **kwargs):
            body=kwargs['json']
            addresses=(body['origin']['address'],body['destination']['address'])
            if self.cfg.home_address in addresses:
                return response(google('14000s'))
            return response(google('1800s'))
        with patch.object(routing.requests,'post',side_effect=direct_only) as api:
            r=self.send()
        self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(api.call_count,2)
        self.assertEqual(api.call_args_list[0].kwargs['json']['origin']['address'],routing.address(first))
        self.assertEqual(api.call_args_list[1].kwargs['json']['destination']['address'],personal)
        self.assertEqual(Inquiry.objects.get(ref=r.json()['reference']).slot.travel_pair,(45,45))
        self.assertNotIn(personal,str(self.client.get('/api/it/schedule/').json()))

    def test_unknown_previous_location_uses_fallback_not_false_home(self):
        self.slot('2030-01-09 08:00',duration=60,category='private')
        with patch.object(routing.requests,'post',return_value=response(google('1200s'))) as api:
            r=self.send()
        self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(api.call_count,1)
        self.assertEqual(api.call_args.kwargs['json']['destination']['address'],self.cfg.home_address)
        self.assertEqual(r.json()['routingState'],'fallback')
        self.assertEqual(Inquiry.objects.get().slot.travel_pair,(90,45))
