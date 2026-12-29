from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import DepartmentHeadProfile, DriverProfile, PickupChangeRequest, StudentProfile, TransportPayment, User
from .services import approve_pickup_change_request


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('username', 'email', 'first_name', 'last_name', 'role', 'is_active')
    list_filter = ('role', 'is_active', 'is_staff')
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Transit Role', {'fields': ('role', 'phone')}),
    )


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = (
        'student_id',
        'transport_student_id',
        'user',
        'transport_status',
        'is_transport_active',
        'department',
        'year_of_study',
        'default_pickup_stop',
        'assigned_route',
    )
    list_filter = ('transport_status', 'is_transport_active', 'department', 'year_of_study')
    search_fields = ('student_id', 'transport_student_id', 'user__username', 'user__first_name', 'user__last_name')


@admin.register(DriverProfile)
class DriverProfileAdmin(admin.ModelAdmin):
    list_display = ('employee_id', 'user', 'license_number', 'experience_years', 'is_available')
    search_fields = ('employee_id', 'license_number', 'user__username', 'user__first_name')


@admin.register(DepartmentHeadProfile)
class DepartmentHeadProfileAdmin(admin.ModelAdmin):
    list_display = ('employee_id', 'user', 'department', 'office_location')
    search_fields = ('employee_id', 'user__username', 'user__first_name')


@admin.register(TransportPayment)
class TransportPaymentAdmin(admin.ModelAdmin):
    list_display = ('payment_ref', 'student', 'pickup_stop', 'route', 'academic_year', 'amount', 'status', 'verified_by', 'verified_at')
    list_filter = ('status', 'academic_year')
    search_fields = ('payment_ref', 'student__student_id', 'student__transport_student_id')


@admin.register(PickupChangeRequest)
class PickupChangeRequestAdmin(admin.ModelAdmin):
    list_display = ('student', 'previous_stop', 'requested_stop', 'previous_fee', 'new_fee', 'fee_difference', 'additional_payment_paid', 'status', 'reviewed_by', 'reviewed_at')
    list_filter = ('status', 'additional_payment_paid')
    search_fields = ('student__student_id', 'student__transport_student_id', 'previous_stop__name', 'requested_stop__name')
    actions = ['approve_requests']

    @admin.action(description='Approve selected pickup change requests')
    def approve_requests(self, request, queryset):
        from django.contrib import messages
        from django.core.exceptions import ValidationError
        ok_count = 0
        for req in queryset:
            try:
                approve_pickup_change_request(req, request.user)
                ok_count += 1
            except ValidationError as exc:
                self.message_user(request, f'{req}: {"; ".join(exc.messages)}', level=messages.ERROR)
        if ok_count:
            self.message_user(request, f'Approved {ok_count} pickup change request(s).')
