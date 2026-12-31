"""Owner-only, confirmed native admin deletion and review snapshot refresh."""
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.contrib.admin.utils import get_deleted_objects
from django.db import transaction
from django.db.models import Q
from projects.review_admin import schedule_review_snapshot
from itdesk.models import Inquiry, ClientReview
from .models import Booking, CalendarSlot, ClientIdentity, Review, LoginCode, NotificationPreference
from .schedule import policy


def owner(request):
    return request.user.is_active and request.user.is_staff and request.user.is_superuser


def published_affected(model, ids):
    if model is Inquiry:
        return ClientReview.objects.filter(inquiry_id__in=ids,published=True).exists()
    if model is Booking:
        return Review.objects.filter(booking_id__in=ids,published=True).exists()
    if model is CalendarSlot:
        return (ClientReview.objects.filter(inquiry__slot_id__in=ids,published=True).exists()
                or Review.objects.filter(booking__slot_id__in=ids,published=True).exists())
    if model in (ClientReview, Review):
        return model.objects.filter(pk__in=ids,published=True).exists()
    return False


def inquiry_plan(queryset, request, site):
    # The automatic slot will be removed by the deletion hook. Display it
    # and its dependencies in the native confirmation, not as a hidden side effect.
    slot_ids = queryset.filter(slot__auto_reserved=True).values_list('slot_id',flat=True)
    slots = CalendarSlot.objects.filter(pk__in=slot_ids)
    other = queryset.exclude(slot__auto_reserved=True)
    return combine(get_deleted_objects(list(other),request,site),
                   get_deleted_objects(list(slots),request,site))


def combine(*plans):
    entries, counts, perms, protected = [], {}, set(), []
    for related, totals, missing, blocked in plans:
        entries.extend(related)
        for label, amount in totals.items():
            counts[label] = counts.get(label,0)+amount
        perms.update(missing)
        protected.extend(blocked)
    return entries, counts, perms, protected


class OwnerDeletionAdmin(admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return owner(request) and super().has_delete_permission(request,obj)

    def get_deleted_objects(self, objs, request):
        if self.model in (Inquiry, Booking):
            return inquiry_plan(self.model.objects.filter(pk__in=[o.pk for o in objs]),request,self.admin_site)
        return super().get_deleted_objects(objs,request)

    @transaction.atomic
    def changeform_view(self, request, object_id=None, form_url='', extra_context=None):
        # Serialize before the object and form are read, not only at save;
        # otherwise a stale open form could resurrect a deleted appointment.
        if request.method == 'POST' and request.user.is_staff:
            policy(lock=True)
        return super().changeform_view(request,object_id,form_url,extra_context)

    @transaction.atomic
    def delete_view(self, request, object_id, extra_context=None):
        if request.method == 'POST' and owner(request):
            policy(lock=True)
        return super().delete_view(request,object_id,extra_context)

    @transaction.atomic
    def changelist_view(self, request, extra_context=None):
        if request.method == 'POST' and owner(request):
            policy(lock=True)
        return super().changelist_view(request,extra_context)

    @transaction.atomic
    def delete_model(self, request, obj):
        from django.core.exceptions import PermissionDenied
        if not self.has_delete_permission(request,obj):
            raise PermissionDenied
        policy(lock=True)
        publish = published_affected(self.model,[obj.pk])
        super().delete_model(request,obj)
        if publish:
            schedule_review_snapshot(request)

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        from django.core.exceptions import PermissionDenied
        if not self.has_delete_permission(request) or any(not self.has_delete_permission(request,o) for o in queryset):
            raise PermissionDenied
        policy(lock=True)
        publish = published_affected(self.model, list(queryset.values_list('pk',flat=True)))
        super().delete_queryset(request,queryset)
        if publish:
            schedule_review_snapshot(request)


class OwnerUserAdmin(OwnerDeletionAdmin, UserAdmin):
    """Client accounts have verified IT records linked by exact email, not
    the canonical anti-abuse identity. Include those records in confirmation.
    A separate limits-record deletion is an explicit reset, not account removal.
    """
    def has_delete_permission(self, request, obj=None):
        return (obj is None or obj.pk != request.user.pk) and super().has_delete_permission(request,obj)

    def _emails(self, objs):
        users = list(objs)
        emails = {u.email.strip().lower() for u in users
                  if u.username.startswith('lesson:') and not u.is_staff and not u.is_superuser and u.email}
        # Do not delete address-owned records while another exact-account user remains.
        return {email for email in emails if not self.model.objects.exclude(pk__in=[u.pk for u in users])
                .filter(username__startswith='lesson:', email__iexact=email).exists()}

    def _inquiries(self, emails):
        if not emails:
            return Inquiry.objects.none()
        condition = Q()
        for email in emails:
            condition |= Q(email__iexact=email)
        return Inquiry.objects.filter(condition)

    def get_deleted_objects(self, objs, request):
        emails = self._emails(objs)
        return combine(super().get_deleted_objects(objs,request),
                       inquiry_plan(self._inquiries(emails),request,self.admin_site),
                       get_deleted_objects(list(LoginCode.objects.filter(pk__in=emails)),request,self.admin_site),
                       get_deleted_objects(list(NotificationPreference.objects.filter(email__in=emails)),request,self.admin_site))

    def _remove_client_records(self, request, objs):
        emails = self._emails(objs)
        inquiries = self._inquiries(emails)
        publish = (ClientReview.objects.filter(inquiry__in=inquiries,published=True).exists()
                   or Review.objects.filter(booking__owner_id__in=[u.pk for u in objs],published=True).exists())
        inquiries.delete()
        for email in emails:
            LoginCode.objects.filter(pk=email).delete()
            NotificationPreference.objects.filter(email__iexact=email).delete()
        if publish:
            schedule_review_snapshot(request)

    @transaction.atomic
    def delete_model(self, request, obj):
        from django.core.exceptions import PermissionDenied
        if not self.has_delete_permission(request,obj):
            raise PermissionDenied
        policy(lock=True)
        self._remove_client_records(request,[obj])
        super().delete_model(request,obj)

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        from django.core.exceptions import PermissionDenied
        if not self.has_delete_permission(request) or any(not self.has_delete_permission(request,u) for u in queryset):
            raise PermissionDenied
        policy(lock=True)
        self._remove_client_records(request,queryset)
        super().delete_queryset(request,queryset)


def register_user_admin():
    user = get_user_model()
    admin.site.unregister(user)
    admin.site.register(user,OwnerUserAdmin)
