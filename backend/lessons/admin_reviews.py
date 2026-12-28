"""One private moderation console; all transitions are explicit and logged."""
from urllib.parse import urlencode

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from itdesk.models import ClientReview
from projects.review_admin import schedule_review_snapshot
from .client_auth import email_identity
from .models import ClientIdentity, Review, REVIEW_REASONS
from .reviews import eligible_it, eligible_lesson, PRIVATE
from .schedule import policy, MADRID
from .admin_deletion import OwnerDeletionAdmin

ROUTE = 'admin:lessons_review_moderation'
MODELS = {'it': ClientReview, 'lesson': Review}
STATES = ('pending', 'published', 'hidden')
STATE_LABELS = {'pending':'На проверке', 'published':'Опубликованы', 'hidden':'Скрыты / отклонены'}
REASONS = dict(REVIEW_REASONS)
FILTERS = {
    'pending': Q(published=False, moderation_reason=''),
    'published': Q(published=True),
    'hidden': Q(published=False) & ~Q(moderation_reason=''),
}


def url(**params):
    return reverse(ROUTE) + '?' + urlencode(params)


def private_query(kind):
    if kind == 'it':
        return ClientReview.objects.select_related('inquiry', 'inquiry__service', 'inquiry__slot')
    return Review.objects.select_related('booking', 'booking__owner', 'booking__direction', 'booking__slot')


def star_strings(value):
    """Filled stars (a trailing ½ for half a star) and the remaining empty ones."""
    value = value or 0
    full, half = int(value), value - int(value) >= .5
    return '★' * full + ('½' if half else ''), '★' * (5 - full - half)


def presentation(kind, review):
    if kind == 'it':
        item = review.inquiry
        email = item.email
        title = item.get_mode_display()
        if item.service_id:
            title += ' · ' + item.service.title
        valid = eligible_it(item, timezone.now())
    else:
        item = review.booking
        email = item.owner.email
        title = str(item.direction)
        valid = eligible_lesson(item, timezone.now())
    duplicate = bool(review.fingerprint and any(
        model.objects.filter(fingerprint=review.fingerprint).exclude(
            pk=review.pk if k == kind else None).exists()
        for k, model in MODELS.items()))
    return dict(kind=kind, pk=review.pk, key=f'{kind}:{review.pk}', name=review.display_name or 'Анонимный клиент',
                email=email, title=title, rating=review.rating, stars=star_strings(review.rating)[0],
                empty_stars=star_strings(review.rating)[1], text=review.text, date=review.created,
                state=review.state, reason=review.get_moderation_reason_display(), valid=valid, duplicate=duplicate,
                delete_url=reverse('admin:'+review._meta.app_label+'_'+review._meta.model_name+'_delete',args=[review.pk]),
                can_publish=valid and bool(review.rating and review.created) and not PRIVATE.search(review.text+' '+review.display_name))


def mutate(request, admin_site):
    if request.POST.get('action') == 'publish_snapshot':
        schedule_review_snapshot(request, manual=True)
        return redirect(reverse(ROUTE))
    kind, ref, action = (request.POST.get(k, '') for k in ('kind', 'id', 'action'))
    reason = request.POST.get('reason', '')
    if (kind not in MODELS or not ref.isascii() or not ref.isdigit() or len(ref) > 12
            or action not in ('publish','hide','queue','block','unblock')
            ):
        return HttpResponseBadRequest('Некорректное действие.')
    with transaction.atomic():
        # Same lock order as submissions and calendar writes. Lock only the
        # review row; nullable joined relations cannot be FOR UPDATE targets.
        policy(lock=True)
        model = MODELS[kind]
        review = model.objects.select_for_update().filter(pk=int(ref)).first()
        if review is None:
            return HttpResponseBadRequest('Отзыв не найден.')
        row = presentation(kind, review)
        if action in ('hide','block') and reason not in REASONS:
            messages.error(request, 'Выберите причину.')
            return redirect(url(status=review.state, selected=row['key']))
        if action in ('block','unblock'):
            identity, _ = ClientIdentity.objects.select_for_update().get_or_create(email=email_identity(row['email'].lower()))
            identity.reviews_blocked = action == 'block'
            identity.reviews_block_reason = reason if action == 'block' else ''
            identity.reviews_blocked_at = timezone.now() if action == 'block' else None
            identity.save(update_fields=['reviews_blocked','reviews_block_reason','reviews_blocked_at'])
            admin_site.get_model_admin(ClientIdentity).log_change(request, identity, 'Ограничение отзывов: ' + (REASONS[reason] if action == 'block' else 'снято'))
        else:
            if action == 'publish' and not row['can_publish']:
                messages.error(request, 'Нельзя публиковать отзыв без оценки или подтверждённой выполненной услуги.')
                return redirect(url(status=review.state, selected=row['key']))
            if not review.rating and action == 'queue':
                messages.error(request, 'Старый отзыв без оценки сохранён в архиве.')
                return redirect(url(status=review.state, selected=row['key']))
            before_state = review.state
            was_published = review.published
            review.published = action == 'publish'
            review.moderation_reason = reason if action == 'hide' else ''
            review.moderated_at = timezone.now()
            review.save(update_fields=['published','moderation_reason','moderated_at'])
            if before_state != review.state:
                from .client_updates import record_update
                record_update('it' if kind=='it' else 'lessons', review.inquiry if kind=='it' else review.booking, 'review')
            admin_site.get_model_admin(model).log_change(request, review, 'Модерация: ' + action + (' · ' + REASONS[reason] if action == 'hide' else ''))
            if was_published or review.published:
                schedule_review_snapshot(request)
        messages.success(request, 'Изменения сохранены.')
        return redirect(url(status=review.state, selected=row['key']))


@require_http_methods(['GET', 'POST'])
def moderation(request, admin_site):
    if not request.user.is_superuser:
        raise PermissionDenied
    if request.method == 'POST':
        return mutate(request, admin_site)
    state = request.GET.get('status', 'pending')
    if state not in STATES:
        state = 'pending'
    search = request.GET.get('q', '').strip()[:150]
    counts = {s:sum(model.objects.filter(FILTERS[s]).count() for model in MODELS.values()) for s in STATES}
    # Fetch only one page of each model's sorted references, then merge.
    # Bounded by the requested page, not by entire review history.
    query_page = request.GET.get('page','1')
    page_num = int(query_page) if query_page.isascii() and query_page.isdigit() and len(query_page) < 6 else 1
    page_num = max(1, page_num)
    queries = {}
    counts_filtered = 0
    for kind in MODELS:
        qs = private_query(kind).filter(FILTERS[state])
        if search:
            related = ('inquiry__email','inquiry__name','inquiry__service__title') if kind == 'it' else ('booking__owner__email','booking__learner')
            q = Q(text__icontains=search) | Q(display_name__icontains=search)
            for field in related:
                q |= Q(**{field+'__icontains':search})
            qs = qs.filter(q)
        queries[kind] = qs
        counts_filtered += qs.count()
    page_size = 20
    pages = max(1, (counts_filtered+page_size-1)//page_size)
    page_num = min(page_num,pages)
    # Only materialize lightweight references for ordering; details limited to
    # the current page. Null (legacy) dates sort last on every DB.
    from django.db.models import F
    refs = []
    for kind, qs in queries.items():
        refs.extend((kind, pk, created) for pk,created in qs.order_by(F('created').desc(nulls_last=True), '-pk').values_list('pk','created')[:page_num*page_size])
    refs.sort(key=lambda r:(r[2] is not None, r[2].timestamp() if r[2] else 0, r[1], r[0]), reverse=True)
    refs = refs[(page_num-1)*page_size:page_num*page_size]
    objects = {kind:queries[kind].in_bulk([pk for k,pk,_ in refs if k==kind]) for kind in MODELS}
    rows = [presentation(k,objects[k][pk]) for k,pk,_ in refs if pk in objects[k]]
    selected = request.GET.get('selected','')
    detail = next((r for r in rows if r['key']==selected), None)
    if detail is None and ':' in selected and not search:
        k, pk = selected.split(':',1)
        if k in MODELS and pk.isascii() and pk.isdigit() and len(pk)<12:
            obj=queries[k].filter(pk=int(pk)).first()
            if obj:
                detail=presentation(k,obj)
    detail = detail or (rows[0] if rows else None)
    if detail:
        identity = ClientIdentity.objects.filter(email=email_identity(detail['email'].lower())).first()
        detail.update(blocked=bool(identity and identity.reviews_blocked),
                      block_reason=identity.get_reviews_block_reason_display() if identity else '')
    for row in rows:
        row['url']=url(status=state, q=search, page=page_num, selected=row['key'])
    with timezone.override(MADRID):
        result = TemplateResponse(request, 'admin/reviews/moderation.html', {
            **admin_site.each_context(request), 'title':'Отзывы клиентов', 'rows':rows, 'detail':detail,
            'tabs':[{'title':STATE_LABELS[s], 'count':counts[s], 'active':s==state, 'url':url(status=s,q=search)} for s in STATES],
            'state':state, 'q':search, 'reasons':REVIEW_REASONS, 'page':page_num, 'pages':pages,
            'prev':url(status=state,q=search,page=page_num-1) if page_num>1 else '',
            'next':url(status=state,q=search,page=page_num+1) if page_num<pages else '',
            'count':counts_filtered,
        })
        result.render()
    return result


class ReviewModerationAdmin(OwnerDeletionAdmin):
    """Moderate from the dashboard, permanently delete via native confirmation."""
    change_list_template = 'admin/reviews/change_list.html'
    list_display = ('__str__', 'rating', 'state', 'created')
    list_filter = ('published', 'rating')
    readonly_fields = ('text','published','rating','display_name','created','moderation_reason','moderated_at','fingerprint')

    def get_readonly_fields(self, request, obj=None):
        return self.readonly_fields + (('booking',) if self.model is Review else ('inquiry',))

    def get_urls(self):
        from django.urls import path
        return [path('moderation/', self.admin_site.admin_view(lambda request: moderation(request,self.admin_site)),
                     name=self.model._meta.app_label+'_'+self.model._meta.model_name+'_moderation')] + super().get_urls()

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def get_actions(self, request):
        return super().get_actions(request)
