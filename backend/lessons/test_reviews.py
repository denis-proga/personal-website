from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.admin.models import LogEntry
from django.db import IntegrityError, transaction
from lessons.test_clients import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from itdesk.models import ClientReview, Inquiry, Service
from .models import Booking, CalendarSlot, ClientIdentity, Direction, Review
from .schedule import parse_start


class ReviewTests(TestCase):
    def setUp(self):
        self.now = parse_start('2030-01-08 10:00')
        self.clock = patch('django.utils.timezone.now', side_effect=lambda: self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.user = self.user_for('a.b+client@gmail.com')
        self.alias = self.user_for('ab@googlemail.com')
        self.other = self.user_for('someone@example.test')
        self.staff = get_user_model().objects.create_user('moderator', is_staff=True)
        self.admin = get_user_model().objects.create_superuser('super', email='admin@example.test', password='test')
        self.client.force_login(self.user)
        self.mod = Client()
        self.mod.force_login(self.admin)
        self.dashboard = reverse('admin:lessons_review_moderation')
        self.service = Service.objects.first()
        self.direction = Direction.objects.first()
        self.payload = dict(rating=2, displayMode='name', displayName='Client M.', consent='true', text='More explanation would help.')

    def user_for(self, email):
        return get_user_model().objects.create_user('lesson:'+email, email=email)

    def inquiry(self, user=None, **changes):
        values = dict(service=self.service, name='PRIVATE NAME', details='PRIVATE DETAILS',
                      email=(user or self.user).email, mode='remote', status='done', email_verified=True,
                      language='en', city='PRIVATE CITY')
        values.update(changes)
        return Inquiry.objects.create(**values)

    def lesson(self, start='2030-01-07 10:00', user=None, **changes):
        return Booking.objects.create(owner=user or self.user, direction=self.direction,
            learner='PRIVATE LEARNER', child=True, slot=CalendarSlot.objects.create(start=parse_start(start),service='lesson'),
            **changes)

    def submit(self, item, client=None, **changes):
        path = f'/api/it/reviews/submit/{item.ref}/' if isinstance(item,Inquiry) else f'/api/lessons/reviews/submit/{item.pk}/'
        return (client or self.client).post(path, dict(self.payload, **changes))

    def moderate(self, review, action, reason='', client=None, status=302):
        kind = 'it' if isinstance(review,ClientReview) else 'lesson'
        response = (client or self.mod).post(self.dashboard, dict(kind=kind, id=review.pk, action=action, reason=reason))
        self.assertEqual(response.status_code,status, response.content[:300])
        review.refresh_from_db()
        return response

    def public(self, kind='it', **query):
        result = Client().get('/api/'+kind+'/reviews/',query)
        self.assertEqual(result.status_code,200)
        self.assertIn('no-store',result['Cache-Control'])
        return result.json()

    def test_calendar_completion_unlocks_review_only_after_manual_confirmation(self):
        from .admin_calendar import week_data
        from .models import ClientUpdate, Notification, NotificationPreference
        from .schedule import MADRID
        slot = CalendarSlot.objects.create(start=parse_start('2030-01-08 09:00'),
            service='it', duration=60, auto_reserved=True, open=False)
        inquiry = self.inquiry(slot=slot, status='confirmed')
        lesson = self.lesson('2030-01-08 08:00')
        # Explicit preference exercises the existing quiet-email rule.
        NotificationPreference.objects.create(email=self.user.email, scope='it', review=True)
        url = reverse('admin:lessons_calendarslot_calendar_mutate')
        def item(record):
            it = isinstance(record, Inquiry)
            return next(row for row in self.client.get('/api/'+('it' if it else 'lessons')+'/cabinet/').json()['items']
                if row['id'] == str(record.ref if it else record.pk))
        def payload(record):
            event = next(e for e in week_data(self.now.astimezone(MADRID).date())['events'] if e['id']==record.slot_id)
            return dict(action='complete', id=event['id'], kind=event['completion']['kind'],
                completionId=event['completion']['id'], expectedStart=event['start'], expectedDuration=event['duration'])
        def complete(data, client=None):
            return (client or self.mod).post(url, data, content_type='application/json')
        for record in (inquiry, lesson):
            before = item(record)
            self.assertEqual(before['status'], 'past')
            self.assertTrue(before['reviewNeedsCompletion'])
            self.assertFalse(before['canReview'])
            self.assertEqual(self.submit(record).json()['code'], 'reviewNotCompleted')
            data = payload(record)
            self.assertIn(complete(data, self.client).status_code, (302, 403))
            self.assertEqual(complete(dict(data, expectedDuration=999)).status_code, 409)
            self.assertEqual(complete(dict(data, completionId=record.pk+100)).status_code, 409)
            original = self.now
            self.now = record.slot.start
            try:
                self.assertEqual(complete(data).status_code, 409)
            finally:
                self.now = original
            result = complete(data)
            self.assertEqual(result.status_code, 200, result.content)
            self.assertEqual(result.json()['count'], 1)
            self.assertEqual(complete(data).json()['count'], 0)
            after = item(record)
            self.assertEqual(after['status'], 'done')
            self.assertFalse(after['reviewNeedsCompletion'])
            self.assertTrue(after['canReview'])
            self.assertEqual(after['unread']['count'],1)
            self.assertEqual(after['unread']['events'],['done'])
        self.assertEqual(ClientUpdate.objects.filter(event='done').count(),2)
        self.assertEqual(Notification.objects.filter(event='done',scope='it').count(),1)
        self.assertEqual(Notification.objects.filter(event='done',scope='lessons').count(),0)
        self.assertFalse(ClientReview.objects.exists())
        self.assertFalse(Review.objects.exists())
        self.assertEqual(self.submit(inquiry).status_code,201)
        self.assertEqual(self.submit(lesson,text='Very clear teaching and helpful examples.').status_code,201)
        self.assertFalse(item(inquiry)['canReview'])
        self.assertEqual(item(inquiry)['review'],'pending')
        self.assertEqual(self.public()['total'],0)
        self.assertEqual(self.public('lessons')['total'],0)

    def test_calendar_completion_rejects_reused_cancelled_and_unlinked_slots(self):
        from .admin_calendar import week_data
        from .schedule import MADRID
        lesson = self.lesson()
        day = self.now.astimezone(MADRID).date()
        event = next(e for e in week_data(day)['events'] if e['id']==lesson.slot_id)
        data = dict(action='complete',id=event['id'],kind='lesson',completionId=lesson.pk,
                    expectedStart=event['start'],expectedDuration=event['duration'])
        lesson.cancelled=True
        lesson.save(update_fields=['cancelled'])
        replacement = Booking.objects.create(owner=self.other,direction=self.direction,learner='Other',slot=lesson.slot)
        url = reverse('admin:lessons_calendarslot_calendar_mutate')
        self.assertEqual(self.mod.post(url,data,content_type='application/json').status_code,409)
        self.assertEqual(self.mod.post(url,dict(data,kind='it'),content_type='application/json').status_code,409)
        replacement.refresh_from_db()
        self.assertFalse(replacement.completed)
        manual = CalendarSlot.objects.create(start=parse_start('2030-01-07 14:00'),service='it',open=False)
        self.assertEqual(self.mod.post(url,dict(data,id=manual.pk,kind='it',
            expectedStart=manual.start.astimezone(MADRID).isoformat(),expectedDuration=manual.duration),
            content_type='application/json').status_code,409)

    def test_completed_verified_exact_owner_and_csrf(self):
        item=self.inquiry()
        self.assertEqual(self.submit(item,Client()).status_code,401)
        alias=Client();alias.force_login(self.alias)
        self.assertEqual(self.submit(item,alias).status_code,404)
        other=Client();other.force_login(self.other)
        self.assertEqual(self.submit(item,other).status_code,404)
        strict=Client(enforce_csrf_checks=True);strict.force_login(self.user)
        self.assertEqual(self.submit(item,strict).status_code,403)
        for kwargs in (dict(status='confirmed'),dict(status='cancelled'),dict(mode='callback'),dict(email_verified=False)):
            self.assertEqual(self.submit(self.inquiry(**kwargs)).json()['code'],'reviewNotCompleted')
        future=CalendarSlot.objects.create(start=parse_start('2030-01-09 12:00'),service='it')
        self.assertEqual(self.submit(self.inquiry(slot=future)).json()['code'],'reviewNotCompleted')
        self.assertEqual(self.client.post(f'/api/it/review/{item.ref}/',{'text':'Old bypass'}).status_code,400)
        self.assertEqual(self.submit(item).status_code,201)
        self.assertEqual(self.submit(item,text='again').json()['code'],'reviewExists')
        r=ClientReview.objects.get(inquiry=item)
        self.assertEqual(r.rating,2)
        self.assertEqual(r.state,'pending')
        self.assertEqual(self.public()['total'],0)
        self.assertEqual(self.client.post(f'/api/it/review/{item.ref}/',{'text':'Old bypass'}).status_code,409)
        # Deliberate ORM/admin deletion also removes a dependent review.
        item.delete()
        self.assertFalse(ClientReview.objects.filter(pk=r.pk).exists())

    def test_lesson_elapsed_not_completed_cancelled_future_and_old_route(self):
        lesson=self.lesson()
        self.assertEqual(self.submit(lesson).status_code,400)
        self.assertEqual(self.submit(self.lesson('2030-01-07 11:00',cancelled=True,completed=True)).status_code,400)
        self.assertEqual(self.submit(self.lesson('2030-01-09 11:00',completed=True)).status_code,400)
        lesson.completed=True;lesson.save(update_fields=['completed'])
        self.assertEqual(self.client.post(f'/api/lessons/bookings/{lesson.pk}/',{'action':'review','text':'Old bypass'}).status_code,400)
        self.assertEqual(self.submit(lesson,displayMode='anonymous',displayName='ignored').status_code,201)
        r=Review.objects.get(booking=lesson)
        self.assertEqual(r.display_name,'')
        self.assertEqual(self.client.post(f'/api/lessons/bookings/{lesson.pk}/',{'action':'review','text':'Old bypass'}).status_code,409)
        self.moderate(r,'publish')
        self.assertEqual(self.public('lessons')['average'],2)
        self.assertEqual(self.public('lessons')['items'][0]['name'],'')
        lesson.completed=False;lesson.save(update_fields=['completed'])
        self.assertEqual(self.public('lessons')['total'],0)

    def test_validate_fields_throttle_and_alias_limit(self):
        item=self.inquiry()
        for change in (dict(rating=0),dict(rating=6),dict(consent='false'),dict(text=' '),dict(text='email@example.test')):
            self.assertEqual(self.submit(item,**change).status_code,400)
        self.assertEqual(self.submit(item).status_code,429)
        alias=Client();alias.force_login(self.alias)
        self.assertEqual(self.submit(self.inquiry(user=self.alias),alias).status_code,429)
        self.now+=timedelta(minutes=1,seconds=1)
        self.assertEqual(self.submit(item).status_code,201)

    def test_half_star_submission_accepts_only_half_steps(self):
        item=self.inquiry()
        for bad in ('0.5','4.3','5.5','4,5','4.50','1.0','0','6'):
            self.assertEqual(self.submit(item,rating=bad).status_code,400,bad)
            self.now+=timedelta(minutes=1,seconds=1)
        self.assertEqual(self.submit(item,rating='4.5').status_code,201)
        self.assertEqual(ClientReview.objects.get(inquiry=item).rating,4.5)
        lesson=self.lesson(completed=True)
        self.now+=timedelta(minutes=1,seconds=1)
        self.assertEqual(self.submit(lesson,rating='1.5').status_code,201)
        self.assertEqual(Review.objects.get(booking=lesson).rating,1.5)

    def test_half_star_distribution_filter_sort_and_average(self):
        for i,rating in enumerate([5,4.5,4.5,1.5,1]):
            ClientReview.objects.create(inquiry=self.inquiry(),rating=rating,text=f'Text {i}',
                                        created=self.now+timedelta(minutes=i),published=True)
        data=self.public(sort='low')
        self.assertEqual(data['total'],5)
        self.assertEqual([x['rating'] for x in data['items']],[1,1.5,4.5,4.5])
        self.assertEqual([data['distribution'][k] for k in ('1','1.5','4','4.5','5')],[1,1,0,2,1])
        self.assertEqual(sorted(data['distribution'],key=float),['1','1.5','2','2.5','3','3.5','4','4.5','5'])
        self.assertAlmostEqual(data['average'],(5+4.5+4.5+1.5+1)/5)
        self.assertEqual(self.public(rating='4.5')['count'],2)
        self.assertEqual(self.public(rating='4')['count'],0)
        self.assertEqual(self.public(rating='5')['count'],1)
        for bad in ('4.3','0.5','4,5'):
            self.assertEqual(Client().get('/api/it/reviews/',{'rating':bad}).status_code,400,bad)
        from django.core.exceptions import ValidationError
        from .models import validate_half_star
        validate_half_star(None);validate_half_star(2.5)
        with self.assertRaises(ValidationError):
            validate_half_star(2.3)

    def test_moderation_negative_hidden_restore_restriction_cross_services(self):
        item=self.inquiry()
        self.assertEqual(self.submit(item,rating=1).status_code,201)
        review=ClientReview.objects.get(inquiry=item)
        self.assertEqual(self.mod.get(self.dashboard).status_code,200)
        self.assertContains(self.mod.get(self.dashboard),'More explanation')
        self.moderate(review,'publish')
        self.assertEqual(review.state,'published')
        public=self.public()
        self.assertEqual(public['average'],1)
        self.assertEqual(set(public['items'][0]),{'id','rating','text','name','date','format'})
        self.assertNotContains(Client().get('/api/it/reviews/'),'PRIVATE')
        self.moderate(review,'hide','abuse')
        self.assertEqual(review.state,'hidden')
        self.assertEqual(self.public()['total'],0)
        self.assertEqual(self.submit(item).json()['code'],'reviewExists')
        self.moderate(review,'publish')
        self.assertEqual(self.public()['total'],1)
        self.moderate(review,'block','spam')
        identity=ClientIdentity.objects.get(email='ab@gmail.com')
        self.assertTrue(identity.reviews_blocked)
        self.assertEqual(identity.status,'new')
        lesson=self.lesson(completed=True)
        self.assertEqual(self.submit(lesson).json()['code'],'reviewBlocked')
        alias=Client();alias.force_login(self.alias)
        self.assertEqual(self.submit(self.inquiry(user=self.alias),alias).json()['code'],'reviewBlocked')
        data=self.client.get('/api/lessons/cabinet/').json()
        self.assertTrue(data['reviewsBlocked'])
        self.assertFalse(next(i for i in data['items'] if i['kind']=='lesson')['canReview'])
        self.moderate(review,'unblock')
        self.assertEqual(self.submit(lesson).status_code,201)
        self.assertGreaterEqual(LogEntry.objects.filter(user=self.admin).count(),5)

    def test_duplicate_signal_admin_permissions_and_required_reason(self):
        items=[self.inquiry(),self.inquiry()]
        for item in items:
            self.assertEqual(self.submit(item).status_code,201)
        review=ClientReview.objects.get(inquiry=items[0])
        self.assertContains(self.mod.get(self.dashboard),'Повтор текста')
        self.assertEqual(self.client.get(self.dashboard).status_code,302)
        c=Client();c.force_login(self.staff)
        self.assertEqual(c.get(self.dashboard).status_code,403)
        self.moderate(review,'publish',client=c,status=403)
        self.assertFalse(review.published)
        self.moderate(review,'hide')
        self.assertEqual(review.state,'pending')
        strict_admin=Client(enforce_csrf_checks=True);strict_admin.force_login(self.admin)
        self.moderate(review,'publish',client=strict_admin,status=403)
        self.assertFalse(review.published)
        self.assertEqual(self.mod.post(self.dashboard,dict(kind='it',id=review.pk,action='delete')).status_code,400)
        self.moderate(review,'publish')
        self.assertEqual(self.public()['total'],1)

    def test_rating_distribution_pagination_filter_and_no_legacy_publication(self):
        for i,rating in enumerate([5,1,3,2,5,4]):
            now=self.now+timedelta(minutes=i)
            item=self.inquiry(mode='visit' if i%2 else 'remote')
            row=ClientReview.objects.create(inquiry=item,rating=rating,text=f'Text {i}',created=now,published=True)
        legacy=ClientReview.objects.create(inquiry=self.inquiry(),text='Legacy',moderation_reason='legacy',created=None)
        self.moderate(legacy,'publish')
        self.assertFalse(legacy.published)
        data=self.public(sort='low')
        self.assertEqual(data['total'],6)
        self.assertEqual(data['count'],6)
        self.assertEqual(data['pages'],2)
        self.assertEqual([x['rating'] for x in data['items']],[1,2,3,4])
        self.assertEqual(self.public(page=2,sort='low')['items'][0]['rating'],5)
        self.assertEqual(self.public(rating=5)['count'],2)
        self.assertEqual(self.public(format='visit')['count'],3)
        self.assertEqual(self.public(rating=5)['distribution']['1'],1)
        self.assertEqual(Client().get('/api/it/reviews/',{'page':'NaN'}).status_code,400)
        with self.assertRaises(IntegrityError),transaction.atomic():
            ClientReview.objects.create(inquiry=self.inquiry(),rating=6,text='bad')
        with self.assertRaises(IntegrityError),transaction.atomic():
            ClientReview.objects.create(inquiry=self.inquiry(),text='bad',published=True)

    def test_admin_lesson_completion_cannot_mark_future_or_cancelled(self):
        for start,cancelled in [('2030-01-09 13:00',False),('2030-01-07 13:00',True),('2030-01-07 14:00',False)]:
            booking=self.lesson(start,cancelled=cancelled)
            path=reverse('admin:lessons_booking_change',args=[booking.pk])
            response=self.mod.post(path,{'completed':'on','notes':'','_save':'Save'})
            booking.refresh_from_db()
            self.assertEqual(booking.completed,'2030-01-07 14:00'==start, response.content[:250])

    def test_public_snapshot_projection_matches_api_and_does_not_export_private_data(self):
        from projects.review_snapshot import public_review_snapshot
        valid = self.inquiry()
        ClientReview.objects.create(inquiry=valid, rating=1, text='Real criticism. 🙂\nSecond paragraph.',
                                    display_name='Public A.', created=self.now, published=True)
        for kwargs in (dict(published=False), dict(published=False, moderation_reason='abuse')):
            ClientReview.objects.create(inquiry=self.inquiry(), rating=5, text='NOT PUBLIC',
                                        created=self.now, **kwargs)
        ClientReview.objects.create(inquiry=self.inquiry(status='confirmed'), rating=5,
                                    text='NOT PUBLIC', created=self.now, published=True)
        booking = self.lesson(completed=True)
        Review.objects.create(booking=booking, rating=4, text='Language lesson', display_name='',
                              created=self.now, published=True)
        snapshot = public_review_snapshot()
        for kind in ('it','lessons'):
            result = self.public(kind)
            copy = snapshot[kind]
            self.assertTrue(copy['complete'])
            for field in ('total','average','distribution','items'):
                self.assertEqual(copy[field],result[field])
        self.assertNotIn('PRIVATE',str(snapshot))
        self.assertNotIn('NOT PUBLIC',str(snapshot))
        self.assertNotIn(self.user.email,str(snapshot))
        self.assertEqual(snapshot['it']['total'],1)
        self.assertEqual(snapshot['lessons']['total'],1)

    def test_snapshot_republishes_after_moderation_and_eligibility_changes(self):
        from django.test import override_settings
        from projects.review_snapshot import public_review_snapshot
        inquiry = self.inquiry()
        self.assertEqual(self.submit(inquiry).status_code,201)
        review = ClientReview.objects.get(inquiry=inquiry)
        uploads = []
        with override_settings(PORTFOLIO_SNAPSHOT_ENABLED=True), patch(
                'projects.review_admin.publish_review_snapshot',
                side_effect=lambda: uploads.append(public_review_snapshot())):
            with self.captureOnCommitCallbacks(execute=True):
                self.moderate(review,'publish')
            self.assertEqual(uploads[-1]['it']['total'],1)
            with self.captureOnCommitCallbacks(execute=True):
                self.moderate(review,'hide','abuse')
            self.assertEqual(uploads[-1]['it']['total'],0)
            with self.captureOnCommitCallbacks(execute=True):
                self.moderate(review,'publish')
            self.assertEqual(uploads[-1]['it']['total'],1)
            # Changing a completed appointment must also refresh the copy.
            booking = self.lesson(completed=True)
            Review.objects.create(booking=booking,rating=4,text='Lesson',created=self.now,published=True)
            path = reverse('admin:lessons_booking_change',args=[booking.pk])
            with self.captureOnCommitCallbacks(execute=True):
                response = self.mod.post(path,{'notes':'','_save':'Save'})
            self.assertEqual(response.status_code,302)
            self.assertEqual(uploads[-1]['lessons']['total'],0)
            count = len(uploads)
            staff = Client();staff.force_login(self.staff)
            strict = Client(enforce_csrf_checks=True);strict.force_login(self.admin)
            self.assertEqual(staff.post(self.dashboard,{'action':'publish_snapshot'}).status_code,403)
            self.assertEqual(strict.post(self.dashboard,{'action':'publish_snapshot'}).status_code,403)
            self.assertEqual(len(uploads),count)
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(self.mod.post(self.dashboard,{'action':'publish_snapshot'}).status_code,302)
            self.assertEqual(len(uploads),count+1)

    def test_snapshot_cloudinary_upload_and_failure_recovery(self):
        import json
        from projects.review_snapshot import publish_review_snapshot, PUBLIC_ID
        with patch('projects.review_snapshot.upload') as upload, patch('projects.review_snapshot.destroy') as destroy:
            publish_review_snapshot()
            call = upload.call_args
            self.assertEqual(json.load(call.args[0])['version'],1)
            self.assertEqual(call.kwargs['public_id'],PUBLIC_ID)
            self.assertEqual(call.kwargs['resource_type'],'raw')
            self.assertTrue(call.kwargs['overwrite'])
            self.assertTrue(call.kwargs['invalidate'])
            destroy.assert_not_called()
            upload.side_effect = RuntimeError('simulated outage')
            with self.assertRaises(RuntimeError):
                publish_review_snapshot()
            self.assertEqual(destroy.call_args.args[0],PUBLIC_ID)
            self.assertTrue(destroy.call_args.kwargs['invalidate'])
