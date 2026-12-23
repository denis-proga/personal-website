"""Private unread counters; no provider, public cache, personal text or polling."""
from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .client_auth import owner
from .models import ClientUpdate, UPDATE_EVENTS


def record_update(scope, item, event):
    if event not in UPDATE_EVENTS:
        return
    if scope == 'it':
        if not item.email_verified:
            return
        ClientUpdate.objects.create(scope='it', inquiry=item, event=event)
    elif scope == 'lessons':
        ClientUpdate.objects.create(scope='lessons', booking=item, event=event)


def record_section(scope, user, section, event):
    ClientUpdate.objects.create(scope=scope, owner=user, section=section, event=event)


def private_updates(request):
    if not owner(request):
        return ClientUpdate.objects.none()
    scope = request.client_scope
    appointments = Q(inquiry__email=request.user.email.lower(), inquiry__email_verified=True) if scope == 'it' else Q(booking__owner=request.user)
    return ClientUpdate.objects.filter(scope=scope).filter(appointments | Q(owner=request.user, section__in=('profile','notifications')))


def unread_count(request):
    return private_updates(request).count()


def update_summary(request):
    """Aggregate in SQL: a long unread history does not grow the JSON payload."""
    rows = private_updates(request)
    field = 'inquiry__ref' if request.client_scope == 'it' else 'booking_id'
    result, sections = {}, {}
    def add(mapping, key, row):
        item = mapping.setdefault(key, {'count':0,'through':0,'events':[]})
        item['count'] += row['count']
        item['through'] = max(item['through'],row['through'])
        item['events'].append(row['event'])
    for row in rows.filter(section='appointment').values(field,'event').annotate(count=Count('pk'),through=Max('pk')):
        add(result,str(row[field]),row)
    for row in rows.exclude(section='appointment').values('section','event').annotate(count=Count('pk'),through=Max('pk')):
        add(sections,row['section'],row)
    return result, sections


@never_cache
@require_POST
@transaction.atomic
def read_updates(request):
    if not owner(request):
        return JsonResponse({'code':'bookingAuth'},status=401)
    # The observed high-water mark prevents a new change arriving during the
    # read from being accidentally cleared. Never accept scope or email input.
    if set(request.POST)!={'section','item','through'} or any(len(request.POST.getlist(k))!=1 for k in request.POST):
        return JsonResponse({},status=400)
    section, item, through=(request.POST[k] for k in ('section','item','through'))
    if not through.isascii() or not through.isdigit() or not 1<=len(through)<=18 or int(through)<1:
        return JsonResponse({},status=400)
    rows = private_updates(request).filter(pk__lte=int(through), section=section)
    if section == 'appointment':
        try:
            if request.client_scope == 'it':
                from uuid import UUID
                rows = rows.filter(inquiry__ref=UUID(item))
            elif item.isascii() and item.isdigit() and 1<=len(item)<=18:
                rows = rows.filter(booking_id=int(item))
            else:
                raise ValueError
        except (ValueError,TypeError):
            return JsonResponse({},status=400)
    elif section not in ('profile','notifications') or item:
        return JsonResponse({},status=400)
    rows.delete()
    return JsonResponse({'ok':True})
