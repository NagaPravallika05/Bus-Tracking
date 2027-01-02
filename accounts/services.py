"""Services for strict pickup location fee lookup & Head-approved pickup change workflow."""
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from routes.models import BusStop, RouteStop, TransportFee
from .models import PickupChangeRequest, StudentProfile


def get_stop_fee(stop: BusStop | None, academic_year: str = '2026-27') -> Decimal:
    if stop is None:
        return Decimal('0.00')
    fee_cfg = TransportFee.objects.filter(academic_year=academic_year, stop=stop, is_active=True).first()
    if fee_cfg:
        return fee_cfg.amount
    rs = RouteStop.objects.select_related('route').filter(stop=stop, route__is_active=True).first()
    if rs and rs.route.annual_transport_fee is not None:
        return rs.route.annual_transport_fee
    return Decimal('0.00')


def submit_pickup_change_request(
    student: StudentProfile,
    requested_stop: BusStop,
    *,
    reason: str = '',
    academic_year: str = '2026-27',
) -> PickupChangeRequest:
    if not student.can_reserve_seats or not student.default_pickup_stop:
        raise ValidationError('Only active students with an approved pickup stop can submit a change request.')
    if not requested_stop.is_active or not requested_stop.is_verified:
        raise ValidationError('Requested pickup stop is not an active verified boarding location.')
    if student.default_pickup_stop_id == requested_stop.id:
        raise ValidationError('Requested pickup stop is already your approved pickup location.')
    if PickupChangeRequest.objects.filter(
        student=student,
        status__in=[PickupChangeRequest.Status.PENDING, PickupChangeRequest.Status.PAYMENT_REQUIRED],
    ).exists():
        raise ValidationError('You already have a pending pickup location change request.')

    prev_fee = get_stop_fee(student.default_pickup_stop, academic_year)
    new_fee = get_stop_fee(requested_stop, academic_year)
    diff = new_fee - prev_fee
    initial_status = (
        PickupChangeRequest.Status.PAYMENT_REQUIRED
        if diff > 0
        else PickupChangeRequest.Status.PENDING
    )
    return PickupChangeRequest.objects.create(
        student=student,
        previous_stop=student.default_pickup_stop,
        requested_stop=requested_stop,
        previous_fee=prev_fee,
        new_fee=new_fee,
        fee_difference=diff,
        status=initial_status,
        reason=(reason or '').strip()[:240],
    )


def approve_pickup_change_request(
    change_req: PickupChangeRequest,
    reviewer,
    *,
    note: str = '',
) -> PickupChangeRequest:
    if not getattr(reviewer, 'is_admin_role', False):
        raise ValidationError('Only the Head of Bus Department can approve pickup location changes.')
    with transaction.atomic():
        locked = PickupChangeRequest.objects.select_for_update(of=('self',)).select_related('student', 'requested_stop').get(pk=change_req.pk)
        if locked.status == PickupChangeRequest.Status.APPROVED:
            return locked
        if locked.fee_difference > 0 and not locked.additional_payment_paid:
            raise ValidationError(
                f'Additional fee payment of INR {locked.fee_difference} must be marked paid before approval.'
            )
        rs = (
            RouteStop.objects.select_related('route')
            .filter(stop=locked.requested_stop, route__is_active=True)
            .first()
        )
        student = StudentProfile.objects.select_for_update().get(pk=locked.student_id)
        student.default_pickup_stop = locked.requested_stop
        student.assigned_route = rs.route if rs else None
        student.save(update_fields=['default_pickup_stop', 'assigned_route'])

        locked.status = PickupChangeRequest.Status.APPROVED
        locked.reviewed_by = reviewer
        locked.reviewed_at = timezone.now()
        locked.review_note = (note or 'Approved by Head of Bus Department.')[:240]
        locked.save(update_fields=['status', 'reviewed_by', 'reviewed_at', 'review_note', 'updated_at'])
        return locked
