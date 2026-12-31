"""Private preference mutation and separately authenticated scheduler trigger."""
from django.conf import settings
from django.db import transaction
from django.http import JsonResponse
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .client_auth import owner
from .models import NotificationPreference, Subscription, NotificationPolicy
from django.utils import timezone
from .notifications import configured, run_queue
from .schedule import policy


@never_cache
@require_POST
@transaction.atomic
def update_preferences(request):
    if not owner(request):
        return JsonResponse({'code':'bookingAuth'},status=401)
    scope=request.client_scope
    fields=('reminder','review','newsletter') if scope=='lessons' else ('reminder','review')
    # Accept legacy clients during rolling deploys, without resetting their
    # new options when they save the older settings form.
    extended = (*fields,'important','reply')
    if set(request.POST)==set(extended):
        fields=extended
    if set(request.POST)!=set(fields) or any(request.POST.getlist(f)!=[request.POST.get(f)] or
                                             request.POST.get(f) not in ('true','false') for f in fields):
        return JsonResponse({'code':'notificationInvalid'},status=400)
    policy(lock=True)
    data={f:request.POST[f]=='true' for f in fields}
    NotificationPreference.objects.update_or_create(email=request.user.email.lower(),scope=scope,
        defaults={key:value for key,value in data.items() if key!='newsletter'})
    if scope=='lessons':
        Subscription.objects.update_or_create(owner=request.user,defaults={'subscribed':data['newsletter']})
    return JsonResponse({'ok':True})


@never_cache
@csrf_exempt
@require_POST
def dispatch_mail(request):
    token = settings.MAIL_JOB_TOKEN
    # No session, public cookies, arbitrary recipient or body can authorize
    # this worker. The bearer is a dedicated high-entropy secret, not an API key.
    if len(token)<32 or not constant_time_compare(request.headers.get('Authorization',''),'Bearer '+token):
        return JsonResponse({},status=403)
    if request.body:
        return JsonResponse({},status=400)
    from .weekly import extend_due
    extend_due(budget=40)
    if not configured():
        return JsonResponse({'ok':False},status=503)
    with transaction.atomic():
        policy(lock=True)
        NotificationPolicy.objects.filter(pk=1).update(last_dispatch_at=timezone.now())
    return JsonResponse({'ok':True,'attempted':run_queue()})
