from decimal import Decimal
from django.db import models
from django.utils import timezone
from django.contrib.auth.hashers import make_password, check_password as django_check_password
from league.models import Member, Gameweek


class TreasuryConfig(models.Model):
    """
    Singleton configuration for Treasury access and admin security settings.
    Stores the hashed treasury admin password in the database.
    """
    admin_password_hash = models.CharField(max_length=255, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Treasury Configuration"
        verbose_name_plural = "Treasury Configuration"

    def __str__(self):
        return "Treasury Admin Security Config"

    @classmethod
    def get_config(cls):
        config = cls.objects.first()
        if not config:
            config = cls.objects.create(admin_password_hash=make_password("@FPLBoyz254??"))
        return config

    def set_admin_password(self, raw_password):
        self.admin_password_hash = make_password(raw_password)
        self.save()

    def check_admin_password(self, raw_password):
        if not self.admin_password_hash:
            # Default fallback if empty
            return raw_password == "@FPLBoyz254??"
        return django_check_password(raw_password, self.admin_password_hash)


WAIVED_FINE_GAMEWEEKS = (1, 2, 19, 38)


def is_prize_rollover_transaction(tx) -> bool:
    """Returns True if a PaymentTransaction is a prize rollover conversion."""
    return bool(tx and tx.transaction_type == 'PRIZE_ROLLOVER')


class PaymentTransaction(models.Model):
    """
    Represents an original incoming M-Pesa payment or prize rollover transaction
    (e.g., Ksh. 400.00 lump-sum paid by a manager in a single transaction).
    Links to one or more per-Gameweek Payment allocations (e.g. GW1: 150, GW2: 150, GW3: 100).
    """
    TRANSACTION_TYPE_CHOICES = (
        ('MPESA', 'M-Pesa Cash Payment'),
        ('PRIZE_ROLLOVER', 'Prize Rollover Conversion'),
        ('MANUAL', 'Manual Adjustment'),
    )

    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name='transactions')
    amount = models.DecimalField(max_digits=10, decimal_places=2, help_text="Total transaction amount received in Ksh.")
    starting_gameweek = models.ForeignKey(Gameweek, on_delete=models.SET_NULL, null=True, blank=True, related_name='starting_transactions')
    mpesa_code = models.CharField(max_length=50, blank=True, null=True, help_text="M-Pesa Transaction Code (e.g. QJH78291KL)")
    timestamp_received = models.DateTimeField(default=timezone.now, help_text="Timestamp when payment was received")
    transaction_type = models.CharField(max_length=20, choices=TRANSACTION_TYPE_CHOICES, default='MPESA')
    notes = models.TextField(blank=True, default="")
    verified = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-timestamp_received', '-created_at']
        verbose_name = "Payment Transaction"
        verbose_name_plural = "Payment Transactions"

    def __str__(self):
        ref_text = f" [{self.mpesa_code}]" if self.mpesa_code else ""
        return f"{self.member.manager_name} - Ksh. {self.amount}{ref_text} ({self.timestamp_received.strftime('%d %b %H:%M')})"

    @property
    def is_late(self):
        """
        Returns True if this specific transaction either:
        1. Settles a late fine (LATE_FINE / FINE allocation), or
        2. Delivered a non-prize CONTRIBUTION allocation strictly after the target GW's kickoff (non-waived, non-pardoned).
        Prize rollover (PRIZE_ROLLOVER) contributions never trigger late fines.
        """
        records = list(self.allocation_records.select_related('payment__gameweek', 'payment__member'))
        if records:
            if any(r.allocation_type in ('LATE_FINE', 'FINE') for r in records):
                return True
            return self.fines_triggered > Decimal('0.00')
        if is_prize_rollover_transaction(self):
            return False
        return self.allocations.filter(is_late=True).exists()

    @property
    def fines_settled(self):
        """Total late fines actually settled/paid inside this transaction."""
        val = self.allocation_records.filter(allocation_type__in=['LATE_FINE', 'FINE']).aggregate(
            models.Sum('amount')
        )['amount__sum']
        return Decimal(str(val or '0.00'))

    @property
    def fines_triggered(self):
        """Total late fines incurred on GWs where this specific transaction paid late (paid or unpaid)."""
        records = list(self.allocation_records.select_related('payment__gameweek', 'payment__member'))
        if not records:
            if is_prize_rollover_transaction(self):
                return Decimal('0.00')
            total = self.allocations.filter(is_late=True, fine_waived=False).aggregate(
                models.Sum('late_fine_amount')
            )['late_fine_amount__sum']
            return Decimal(str(total or '0.00'))

        seen_gws = set()
        total = Decimal('0.00')
        for r in records:
            p = r.payment
            gw = p.gameweek
            if gw.id in seen_gws:
                continue
            if r.allocation_type in ('LATE_FINE', 'FINE'):
                seen_gws.add(gw.id)
                total += r.amount
                continue
            if is_prize_rollover_transaction(self):
                continue
            if gw.number in WAIVED_FINE_GAMEWEEKS or gw.number < getattr(p.member, 'joined_gameweek', 1):
                continue
            if p.is_fine_waived:
                continue
            if gw.start_time and self.timestamp_received and self.timestamp_received > gw.start_time:
                seen_gws.add(gw.id)
                total += p.late_fine_amount if p.late_fine_amount > Decimal('0.00') else Decimal('50.00')
        return total

    @property
    def total_fines(self):
        """Total late fines settled or triggered by this transaction."""
        settled = self.fines_settled
        if settled > Decimal('0.00'):
            return settled
        return self.fines_triggered

    @property
    def allocations_list(self):
        """Returns ordered list of per-GW allocations"""
        return self.allocations.select_related('gameweek').order_by('gameweek__number')

    @staticmethod
    def _format_ksh(amount: Decimal) -> str:
        val = Decimal(str(amount or '0.00')).quantize(Decimal('0.01'))
        if val == val.to_integral_value():
            return f"Ksh. {int(val):,}"
        return f"Ksh. {val:,.2f}"

    @property
    def allocations_summary_text(self):
        """Returns a clean summary string like: GW 1 (Ksh. 150) • GW 2 (Ksh. 150) • GW 7 (Ksh. 50 Fine)"""
        records = list(
            self.allocation_records.select_related('payment__gameweek').order_by(
                'payment__gameweek__number', 'allocation_type', 'id'
            )
        )
        if records:
            parts = []
            for r in records:
                amt_txt = self._format_ksh(r.amount)
                if r.allocation_type in ('LATE_FINE', 'FINE'):
                    parts.append(f"GW {r.payment.gameweek.number} ({amt_txt} Fine)")
                else:
                    parts.append(f"GW {r.payment.gameweek.number} ({amt_txt})")
            return " • ".join(parts)
        allocs = list(self.allocations_list)
        if not allocs:
            gw_num = self.starting_gameweek.number if self.starting_gameweek else 1
            return f"GW {gw_num} ({self._format_ksh(self.amount)})"
        return " • ".join([f"GW {a.gameweek.number} ({self._format_ksh(a.amount_paid)})" for a in allocs])


class Payment(models.Model):
    """
    Represents a weekly contribution payment made by a member for a gameweek.
    Standard amount: Ksh. 150.
    Late fine: Ksh. 50 (if timestamp_received > gameweek.deadline_time).
    Waiver: GW1, GW2, GW19, and GW38 have no late fines.
    """
    transaction = models.ForeignKey(
        PaymentTransaction,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='allocations',
        help_text="Parent M-Pesa transaction this allocation belongs to"
    )
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name='payments')
    gameweek = models.ForeignKey(Gameweek, on_delete=models.CASCADE, related_name='payments')
    amount_paid = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('150.00'),
        help_text="Amount paid in Ksh."
    )
    timestamp_received = models.DateTimeField(
        default=timezone.now,
        help_text="Timestamp when M-Pesa payment was received"
    )
    mpesa_code = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        help_text="M-Pesa transaction reference (e.g. QJH78291KL)"
    )
    verified = models.BooleanField(
        default=True,
        help_text="Whether this payment has been verified by the treasurer"
    )
    is_late = models.BooleanField(
        default=False,
        help_text="Automatically set to True if received after the official GW deadline (except waived GWs)"
    )
    late_fine_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Late fine assessed (routed into BBQ Pot, typically Ksh. 50)"
    )
    fine_paid = models.BooleanField(
        default=False,
        help_text="Whether the late fine (Ksh. 50) has been paid/settled by the member"
    )
    fine_waived = models.BooleanField(
        default=False,
        help_text="True if late fine was explicitly waived (never reinstated on reconciliation)"
    )
    fine_waived_reason = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Reason for fine waiver or pardon"
    )
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('member', 'gameweek')
        ordering = ['-timestamp_received', '-gameweek__number']
        verbose_name = "Payment"
        verbose_name_plural = "Payments"

    def __str__(self):
        late_tag = " [LATE]" if self.is_late else ""
        return f"{self.member.manager_name} - GW {self.gameweek.number} - Ksh. {self.amount_paid}{late_tag}"

    def get_active_exemption(self):
        """Returns active MemberGameweekExemption for this (member, gameweek) if one exists."""
        if not self.member_id or not self.gameweek_id:
            return None
        return MemberGameweekExemption.objects.filter(
            member_id=self.member_id,
            gameweek_id=self.gameweek_id,
            is_active=True
        ).first()

    def check_is_late(self):
        """
        Check if any non-prize payment was received strictly after the gameweek starts
        (when the first match kicks off).
        Waiver gameweeks (GW1, GW2, GW19, GW38), GW pardons, and prize rollover contributions
        never incur late fines.
        When TransactionAllocation records exist, evaluates exact timestamps of non-prize CONTRIBUTION allocations.
        """
        if self.gameweek and self.gameweek.number in WAIVED_FINE_GAMEWEEKS:
            return False
        if self.member and self.gameweek and self.gameweek.number < getattr(self.member, 'joined_gameweek', 1):
            return False
        exemption = self.get_active_exemption()
        if exemption and exemption.exemption_type == 'GW_PARDON':
            return False

        if not (self.gameweek and self.gameweek.start_time):
            return False

        if self.pk:
            contrib_allocs = list(
                self.allocation_records.filter(allocation_type='CONTRIBUTION').select_related('transaction')
            )
            if contrib_allocs:
                return any(
                    a.transaction
                    and not is_prize_rollover_transaction(a.transaction)
                    and a.transaction.timestamp_received
                    and a.transaction.timestamp_received > self.gameweek.start_time
                    for a in contrib_allocs
                )

        if self.transaction_id and self.transaction:
            if is_prize_rollover_transaction(self.transaction):
                return False
        elif 'PRIZE' in (self.mpesa_code or '').upper():
            return False

        if self.timestamp_received:
            return self.timestamp_received > self.gameweek.start_time
        return False

    @property
    def is_fine_waived(self) -> bool:
        if self.gameweek and self.gameweek.number in WAIVED_FINE_GAMEWEEKS:
            return True
        if self.fine_waived:
            return True
        exemption = self.get_active_exemption()
        return bool(exemption and exemption.is_active)

    @property
    def fine_paid_amount(self) -> Decimal:
        """Exact amount of late fine paid for this GW payment."""
        if not self.is_late or self.is_fine_waived or self.late_fine_amount <= Decimal('0.00'):
            return Decimal('0.00')
        if self.pk:
            fine_alloc = self.allocation_records.filter(
                allocation_type__in=['LATE_FINE', 'FINE']
            ).aggregate(total=models.Sum('amount'))['total']
            if fine_alloc:
                return min(self.late_fine_amount, Decimal(str(fine_alloc)))
        if self.fine_paid:
            return self.late_fine_amount
        if self.amount_paid > Decimal('150.00'):
            return min(self.late_fine_amount, self.amount_paid - Decimal('150.00'))
        return Decimal('0.00')

    @property
    def fine_balance_due(self) -> Decimal:
        if not self.is_late or self.is_fine_waived or self.fine_paid:
            return Decimal('0.00')
        return max(Decimal('0.00'), self.late_fine_amount - self.fine_paid_amount)

    @property
    def is_fine_due(self) -> bool:
        """True if this payment incurred a late fine that hasn't been paid or waived yet"""
        return bool(
            self.is_late
            and not self.is_fine_waived
            and self.late_fine_amount > Decimal('0.00')
            and self.fine_balance_due > Decimal('0.00')
        )

    @property
    def total_due_target(self) -> Decimal:
        """Standard contribution (Ksh. 150) plus unpaid fine if late and not waived"""
        return Decimal('150.00') + self.fine_balance_due

    @property
    def balance_due(self) -> Decimal:
        """Remaining unpaid contribution and unpaid fine balance for this gameweek"""
        unpaid_contrib = max(Decimal('0.00'), Decimal('150.00') - self.amount_paid)
        return unpaid_contrib + self.fine_balance_due

    @property
    def is_fully_cleared(self) -> bool:
        """True if the member has paid the contribution in full and cleared any non-waived late fines"""
        return self.amount_paid >= Decimal('150.00') and not self.is_fine_due

    @property
    def funding_breakdown(self) -> str:
        """
        Returns a human-readable breakdown of funding sources for this payment.
        e.g. 'Ksh. 75.00 (Cash) + Ksh. 75.00 (Prize)' or 'Ksh. 150.00 (Cash)'
        """
        records = list(self.allocation_records.select_related('transaction').all())
        if not records:
            if "PRIZE" in (self.mpesa_code or ""):
                return f"Ksh. {self.amount_paid:,.2f} (Prize)"
            return f"Ksh. {self.amount_paid:,.2f} (Cash)"
        parts = []
        for r in records:
            tx_type = "Prize" if r.transaction.transaction_type == 'PRIZE_ROLLOVER' else "Cash"
            suffix = " Fine" if r.allocation_type in ('LATE_FINE', 'FINE') else ""
            parts.append(f"Ksh. {r.amount:,.2f} ({tx_type}{suffix})")
        return " + ".join(parts)

    def save(self, *args, **kwargs):
        exemption = self.get_active_exemption()
        gw_num = self.gameweek.number if self.gameweek else None
        is_joined_pardon = bool(self.member and gw_num and gw_num < getattr(self.member, 'joined_gameweek', 1))

        # Auto-compute late status while strictly preserving waivers & pardons
        if gw_num in WAIVED_FINE_GAMEWEEKS or is_joined_pardon or (exemption and exemption.exemption_type == 'GW_PARDON'):
            self.is_late = False
            self.late_fine_amount = Decimal('0.00')
            self.fine_waived = True
            self.fine_paid = False
            if not self.fine_waived_reason:
                if is_joined_pardon:
                    self.fine_waived_reason = f"Joined in GW {self.member.joined_gameweek} (Pardon)"
                elif exemption and exemption.reason:
                    self.fine_waived_reason = exemption.reason
                elif gw_num in WAIVED_FINE_GAMEWEEKS:
                    self.fine_waived_reason = f"GW {gw_num} League Fine Waiver"
        elif self.fine_waived or (exemption and exemption.exemption_type == 'FINE_WAIVER'):
            # Preserve explicit fine waiver and never reinstate fine amount!
            self.fine_waived = True
            self.is_late = self.check_is_late()
            self.late_fine_amount = Decimal('0.00')
            self.fine_paid = False
            if exemption and exemption.reason and not self.fine_waived_reason:
                self.fine_waived_reason = exemption.reason
        else:
            calculated_late = self.check_is_late()
            self.is_late = calculated_late
            if self.is_late:
                if not self.late_fine_amount or self.late_fine_amount == Decimal('0.00'):
                    self.late_fine_amount = Decimal('50.00')
            else:
                self.late_fine_amount = Decimal('0.00')
                self.fine_paid = False

        super().save(*args, **kwargs)


class TransactionAllocation(models.Model):
    """
    Detailed ledger linking a PaymentTransaction to a specific Gameweek Payment.
    Tracks how much of each transaction went into which Gameweek payment.
    Enables multiple transactions to fund a single Gameweek (e.g. 75 cash + 75 prize,
    or two 75 cash installments) and allows deleting one transaction without deleting
    the other or corrupting the payment.
    """
    transaction = models.ForeignKey(
        PaymentTransaction,
        on_delete=models.CASCADE,
        related_name='allocation_records',
        help_text="Parent payment transaction"
    )
    payment = models.ForeignKey(
        Payment,
        on_delete=models.CASCADE,
        related_name='allocation_records',
        help_text="Target Gameweek payment record"
    )
    ALLOCATION_TYPE_CHOICES = (
        ('CONTRIBUTION', 'Gameweek Contribution'),
        ('LATE_FINE', 'Late Fine Settlement'),
    )

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Amount allocated from this transaction to this payment in Ksh."
    )
    allocation_type = models.CharField(
        max_length=20,
        choices=ALLOCATION_TYPE_CHOICES,
        default='CONTRIBUTION',
        help_text="Whether this allocation covers the base GW contribution or a late fine"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']
        verbose_name = "Transaction Allocation"
        verbose_name_plural = "Transaction Allocations"

    def __str__(self):
        return f"Tx #{self.transaction_id} -> GW {self.payment.gameweek.number} (Ksh. {self.amount})"


class PrizePayout(models.Model):
    """
    Tracks cash payouts and prize distributions disbursed to managers.
    Ensures disbursed prize money is deducted from available rollover balances.
    """
    PAYOUT_METHOD_CHOICES = (
        ('MPESA_CASH', 'M-Pesa Cash Disbursal'),
        ('REINVESTED', 'Reinvested in Future GWs'),
    )
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name='prize_payouts')
    gameweek = models.ForeignKey(Gameweek, on_delete=models.SET_NULL, null=True, blank=True, related_name='prize_payouts')
    transaction = models.ForeignKey(
        PaymentTransaction,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='prize_payouts',
        help_text="Parent transaction if this payout was reinvested"
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2, help_text="Amount disbursed in Ksh.")
    payout_method = models.CharField(max_length=20, choices=PAYOUT_METHOD_CHOICES, default='MPESA_CASH')
    mpesa_reference = models.CharField(max_length=50, blank=True, null=True, help_text="Outgoing M-Pesa Transaction Ref (e.g. QLK983021LK)")
    notes = models.TextField(blank=True, default="")
    disbursed_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-disbursed_at']
        verbose_name = "Prize Payout"
        verbose_name_plural = "Prize Payouts"

    def __str__(self):
        return f"{self.member.manager_name} - Ksh. {self.amount} ({self.payout_method})"


class MemberGameweekExemption(models.Model):
    """
    Explicit fine waiver or full gameweek pardon granted for a specific member and gameweek.
    Preserved across all ledger recalculations and reconciliations so waived/pardoned fines
    are never automatically reinstated.
    """
    EXEMPTION_TYPE_CHOICES = (
        ('FINE_WAIVER', 'Late Fine Waiver'),
        ('GW_PARDON', 'Full Gameweek Pardon'),
    )
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name='exemptions')
    gameweek = models.ForeignKey(Gameweek, on_delete=models.CASCADE, related_name='exemptions')
    exemption_type = models.CharField(max_length=20, choices=EXEMPTION_TYPE_CHOICES, default='FINE_WAIVER')
    reason = models.CharField(max_length=255, blank=True, default="")
    granted_by = models.CharField(max_length=100, default='Treasurer')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('member', 'gameweek')
        ordering = ['member__manager_name', 'gameweek__number']
        verbose_name = "Member Gameweek Exemption"
        verbose_name_plural = "Member Gameweek Exemptions"

    def __str__(self):
        return f"{self.member.manager_name} - GW {self.gameweek.number} ({self.get_exemption_type_display()})"


class AuditLog(models.Model):
    """
    Log of treasury activities, syncs, reminders, and payment updates.
    """
    ACTION_CHOICES = (
        ('PAYMENT_CREATED', 'Payment Created'),
        ('PAYMENT_UPDATED', 'Payment Updated'),
        ('PAYMENT_DELETED', 'Payment Deleted'),
        ('PRIZE_DISBURSED', 'Prize Disbursed via M-Pesa'),
        ('PRIZE_PAYOUT_DELETED', 'Prize Payout Deleted'),
        ('REMINDER_GENERATED', 'Reminder Generated'),
        ('FPL_SYNC', 'FPL Sync Performed'),
        ('PAYOUT_CALCULATED', 'Payout Calculated'),
        ('RECONCILIATION_RUN', 'Ledger Reconciliation Performed'),
        ('FINE_WAIVED', 'Late Fine Waived'),
        ('GW_PARDONED', 'Gameweek Pardoned'),
        ('TREASURY_UNLOCKED', 'Treasury Unlocked with Admin Password'),
    )

    action = models.CharField(max_length=50, choices=ACTION_CHOICES)
    description = models.TextField()
    performed_by = models.CharField(max_length=100, default='System / Treasurer')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = "Audit Log"
        verbose_name_plural = "Audit Logs"

    def __str__(self):
        return f"[{self.created_at.strftime('%Y-%m-%d %H:%M')}] {self.action}: {self.description[:50]}"

