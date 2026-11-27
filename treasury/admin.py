from django.contrib import admin
from django.utils.html import format_html
from treasury.models import (
    Payment,
    PaymentTransaction,
    TransactionAllocation,
    PrizePayout,
    MemberGameweekExemption,
    AuditLog,
)


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        'member',
        'gameweek',
        'display_amount',
        'display_late_badge',
        'display_late_fine',
        'fine_paid',
        'fine_waived',
        'mpesa_code',
        'timestamp_received',
        'verified',
    )
    list_filter = ('gameweek', 'is_late', 'fine_paid', 'fine_waived', 'verified')
    search_fields = ('member__manager_name', 'member__team_name', 'mpesa_code', 'notes', 'fine_waived_reason')
    date_hierarchy = 'timestamp_received'

    def display_amount(self, obj):
        return f"Ksh. {obj.amount_paid:,.2f}"
    display_amount.short_description = "Amount"

    def display_late_badge(self, obj):
        if obj.is_fine_waived:
            return format_html(
                '<span style="background-color: #7c3aed; color: white; padding: 2px 6px; border-radius: 4px; font-weight: bold; font-size: 11px;">WAIVED</span>'
            )
        if obj.is_late:
            return format_html(
                '<span style="background-color: #d97706; color: white; padding: 2px 6px; border-radius: 4px; font-weight: bold; font-size: 11px;">LATE (+50 BBQ)</span>'
            )
        return format_html(
            '<span style="background-color: #059669; color: white; padding: 2px 6px; border-radius: 4px; font-weight: bold; font-size: 11px;">ON TIME</span>'
        )
    display_late_badge.short_description = "Status"

    def display_late_fine(self, obj):
        if obj.is_fine_waived:
            return format_html('<span style="color: #a78bfa; font-weight: bold;">Waived</span>')
        if obj.is_late and obj.late_fine_amount > 0:
            return format_html(
                '<span style="color: #d97706; font-weight: bold;">Ksh. {:,.2f}</span>',
                obj.late_fine_amount
            )
        return "-"
    display_late_fine.short_description = "Late Fine"


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = ('member', 'amount', 'transaction_type', 'mpesa_code', 'starting_gameweek', 'timestamp_received', 'verified')
    list_filter = ('transaction_type', 'verified')
    search_fields = ('member__manager_name', 'mpesa_code', 'notes')
    date_hierarchy = 'timestamp_received'


@admin.register(TransactionAllocation)
class TransactionAllocationAdmin(admin.ModelAdmin):
    list_display = ('transaction', 'payment', 'allocation_type', 'amount', 'created_at')
    list_filter = ('allocation_type',)
    search_fields = ('payment__member__manager_name', 'transaction__mpesa_code')


@admin.register(PrizePayout)
class PrizePayoutAdmin(admin.ModelAdmin):
    list_display = ('member', 'gameweek', 'payout_method', 'amount', 'mpesa_reference', 'disbursed_at')
    list_filter = ('payout_method',)
    search_fields = ('member__manager_name', 'mpesa_reference', 'notes')


@admin.register(MemberGameweekExemption)
class MemberGameweekExemptionAdmin(admin.ModelAdmin):
    list_display = ('member', 'gameweek', 'exemption_type', 'reason', 'granted_by', 'is_active', 'created_at')
    list_filter = ('exemption_type', 'is_active', 'gameweek')
    search_fields = ('member__manager_name', 'reason', 'granted_by')


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'action', 'description', 'performed_by')
    list_filter = ('action', 'performed_by')
    search_fields = ('description', 'performed_by')
    readonly_fields = ('action', 'description', 'performed_by', 'created_at')
