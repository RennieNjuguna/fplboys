from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from league.models import Member, Gameweek
from treasury.models import (
    Payment,
    AuditLog,
    PrizePayout,
    PaymentTransaction,
    TransactionAllocation,
    MemberGameweekExemption,
    WAIVED_FINE_GAMEWEEKS
)


def models_sum(field_name):
    return Sum(field_name)


def get_member_available_prize_balance(member: Member) -> Decimal:
    """
    Computes a member's available prize winnings that haven't yet been disbursed or converted to payments.
    Available = Total Prizes Won (finished GWs) - Cash Disbursed (M-Pesa) - Active Reinvested in Payments.
    Self-healing: Active reinvestments are derived from active TransactionAllocation records so deleting
    or editing payments instantly and reversibly restores prize winnings without ghost deductions.
    """
    total_won = member.total_prizes_won

    cash_disbursed = PrizePayout.objects.filter(
        member=member,
        payout_method='MPESA_CASH'
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')

    # Active reinvested allocations tied to active verified payments
    active_prize_allocations = TransactionAllocation.objects.filter(
        transaction__member=member,
        transaction__transaction_type='PRIZE_ROLLOVER',
        payment__verified=True
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')

    if active_prize_allocations == Decimal('0.00'):
        # Fallback for any legacy prize payments that lack TransactionAllocation records
        legacy_reinvested = Payment.objects.filter(
            member=member,
            mpesa_code__icontains="PRIZE",
            verified=True
        ).aggregate(total=Sum('amount_paid'))['total'] or Decimal('0.00')
        active_prize_allocations = legacy_reinvested

    available = total_won - cash_disbursed - active_prize_allocations
    return max(Decimal('0.00'), available)


def record_cash_payout(member: Member, amount: Decimal, gameweek=None, mpesa_reference=None, notes=None):
    """
    Records a cash prize payout sent directly to the winner via M-Pesa.
    Deducts the amount from their available prize balance.
    """
    available = get_member_available_prize_balance(member)
    if amount > available:
        raise ValueError(f"Cannot disburse Ksh. {amount}. Only Ksh. {available} available in prize balance.")

    payout = PrizePayout.objects.create(
        member=member,
        gameweek=gameweek,
        amount=amount,
        payout_method='MPESA_CASH',
        mpesa_reference=mpesa_reference,
        notes=notes or "Cash prize disbursed via M-Pesa",
        disbursed_at=timezone.now()
    )

    AuditLog.objects.create(
        action='PRIZE_DISBURSED',
        description=f"Disbursed Ksh. {amount:,.2f} cash prize to {member.manager_name} via M-Pesa. Ref: {mpesa_reference or 'N/A'}",
        performed_by='Treasurer'
    )
    return payout


def _record_allocation_and_payout(
    transaction_obj: PaymentTransaction,
    payment: Payment,
    amount: Decimal,
    allocation_type: str,
    is_prize: bool,
    timestamp,
):
    """Create or merge a TransactionAllocation (and REINVESTED PrizePayout when prize-funded)."""
    existing_alloc = TransactionAllocation.objects.filter(
        transaction=transaction_obj,
        payment=payment,
        allocation_type=allocation_type,
    ).first()
    if existing_alloc:
        existing_alloc.amount += amount
        existing_alloc.save(update_fields=['amount'])
    else:
        TransactionAllocation.objects.create(
            transaction=transaction_obj,
            payment=payment,
            amount=amount,
            allocation_type=allocation_type,
        )

    if is_prize:
        is_fine = allocation_type in ('LATE_FINE', 'FINE')
        note_tag = 'fine' if is_fine else 'contribution'
        note_text = (
            f"Reinvested prize into GW {payment.gameweek.number} late fine"
            if is_fine
            else f"Reinvested prize into GW {payment.gameweek.number} contribution"
        )
        existing_payout = PrizePayout.objects.filter(
            member=payment.member,
            gameweek=payment.gameweek,
            transaction=transaction_obj,
            payout_method='REINVESTED',
            notes__icontains=note_tag,
        ).first()
        if existing_payout:
            existing_payout.amount += amount
            existing_payout.save(update_fields=['amount'])
        else:
            PrizePayout.objects.create(
                member=payment.member,
                gameweek=payment.gameweek,
                transaction=transaction_obj,
                amount=amount,
                payout_method='REINVESTED',
                notes=note_text,
                disbursed_at=timestamp,
            )


def _settle_payment_fine(
    transaction_obj: PaymentTransaction,
    payment: Payment,
    remaining_balance: Decimal,
    is_prize: bool,
    timestamp,
) -> Decimal:
    """Settle up to remaining_balance toward a payment's unpaid late fine; returns amount used."""
    if remaining_balance <= Decimal('0.00'):
        return Decimal('0.00')
    if (
        not payment.is_late
        or payment.fine_paid
        or payment.is_fine_waived
        or payment.gameweek.number in WAIVED_FINE_GAMEWEEKS
        or not payment.check_is_late()
    ):
        return Decimal('0.00')

    fine_due = payment.fine_balance_due
    if fine_due <= Decimal('0.00'):
        return Decimal('0.00')

    fine_pay = min(remaining_balance, fine_due)
    if fine_pay <= Decimal('0.00'):
        return Decimal('0.00')

    _record_allocation_and_payout(
        transaction_obj=transaction_obj,
        payment=payment,
        amount=fine_pay,
        allocation_type='LATE_FINE',
        is_prize=is_prize,
        timestamp=timestamp,
    )
    if fine_pay >= fine_due:
        payment.fine_paid = True
        payment.save(update_fields=['fine_paid'])
    return fine_pay


def allocate_payment_with_rollover(
    member: Member,
    start_gw: Gameweek = None,
    total_amount: Decimal = Decimal('150.00'),
    timestamp=None,
    mpesa_code: str = None,
    notes: str = None,
    verified: bool = True,
    is_prize: bool = False,
    transaction_obj: PaymentTransaction = None,
    create_audit_log: bool = True,
) -> list:
    """
    Unified payment and prize rollover allocation engine:
    1. Records the parent PaymentTransaction capturing the exact incoming payment amount (e.g. Ksh. 400).
    2. Distributes funds starting at start_gw in increments up to standard Ksh. 150.00 per GW using FIFO.
    3. Correctly adds to existing partial payments (e.g. 75 + 75 = 150.00) without overwriting.
    4. Automatically cascades any excess funds (> 150.00 or balance excess) forward to subsequent unpaid/partially paid GWs.
    5. Guarantees no single GW payment exceeds Ksh. 150.00 standard contribution.
    6. Records explicit TransactionAllocation records linking each transaction portion to the target payment.
    """
    if timestamp is None:
        timestamp = timezone.now()

    total_amount_dec = Decimal(str(total_amount))
    remaining_balance = total_amount_dec
    standard_rate = Decimal('150.00')
    created_payments = []

    # Query candidate gameweeks starting from start_gw.number (or member's joined_gameweek)
    min_gw = getattr(member, 'joined_gameweek', 1)
    if start_gw:
        min_gw = max(start_gw.number, min_gw)
    query = Gameweek.objects.filter(number__gte=min_gw).order_by('number')

    candidate_gws = list(query)
    start_gw_target = start_gw

    with transaction.atomic():
        if transaction_obj is None:
            tx_type = 'PRIZE_ROLLOVER' if is_prize else 'MPESA'
            transaction_obj = PaymentTransaction.objects.create(
                member=member,
                amount=total_amount_dec,
                starting_gameweek=start_gw_target,
                mpesa_code=mpesa_code or ("PRIZE-WINNINGS" if is_prize else None),
                timestamp_received=timestamp,
                transaction_type=tx_type,
                notes=notes or "",
                verified=verified
            )

        # First check and settle any unpaid late fines if funds are provided
        pardoned_gw_ids = set(
            MemberGameweekExemption.objects.filter(
                member=member, exemption_type='GW_PARDON', is_active=True
            ).values_list('gameweek_id', flat=True)
        )
        waived_gw_ids = set(
            MemberGameweekExemption.objects.filter(
                member=member, exemption_type='FINE_WAIVER', is_active=True
            ).values_list('gameweek_id', flat=True)
        )

        unpaid_fine_payments = Payment.objects.filter(
            member=member,
            verified=True,
            is_late=True,
            fine_paid=False,
            fine_waived=False,
            late_fine_amount__gt=Decimal('0.00'),
        ).exclude(gameweek__number__in=WAIVED_FINE_GAMEWEEKS).exclude(
            gameweek__number__lt=getattr(member, 'joined_gameweek', 1)
        ).exclude(gameweek_id__in=pardoned_gw_ids | waived_gw_ids).order_by('gameweek__number')

        for fine_p in unpaid_fine_payments:
            if remaining_balance <= Decimal('0.00'):
                break
            fine_pay = _settle_payment_fine(
                transaction_obj=transaction_obj,
                payment=fine_p,
                remaining_balance=remaining_balance,
                is_prize=is_prize,
                timestamp=timestamp,
            )
            if fine_pay > Decimal('0.00'):
                remaining_balance -= fine_pay
                if fine_p not in created_payments:
                    created_payments.append(fine_p)

        first_allocated_gw = None
        for gw in candidate_gws:
            if remaining_balance <= Decimal('0.00'):
                break
            if gw.id in pardoned_gw_ids:
                continue

            existing_payment = Payment.objects.filter(member=member, gameweek=gw).first()
            current_paid = existing_payment.amount_paid if existing_payment else Decimal('0.00')

            if current_paid >= standard_rate:
                if existing_payment:
                    fine_pay = _settle_payment_fine(
                        transaction_obj=transaction_obj,
                        payment=existing_payment,
                        remaining_balance=remaining_balance,
                        is_prize=is_prize,
                        timestamp=timestamp,
                    )
                    if fine_pay > Decimal('0.00'):
                        remaining_balance -= fine_pay
                        if existing_payment not in created_payments:
                            created_payments.append(existing_payment)
                continue  # Already fully paid, rollover to next GW

            needed = standard_rate - current_paid
            allocating = min(remaining_balance, needed)
            if allocating <= Decimal('0.00'):
                continue

            if first_allocated_gw is None:
                first_allocated_gw = gw
                if transaction_obj and (transaction_obj.starting_gameweek is None or start_gw is None):
                    transaction_obj.starting_gameweek = gw
                    transaction_obj.save(update_fields=['starting_gameweek'])

            is_first = (gw == first_allocated_gw)

            target_payment = None
            if existing_payment:
                existing_payment.amount_paid += allocating
                if existing_payment.amount_paid > standard_rate:
                    existing_payment.amount_paid = standard_rate

                if timestamp and (not existing_payment.timestamp_received or timestamp > existing_payment.timestamp_received):
                    existing_payment.timestamp_received = timestamp

                if not existing_payment.transaction:
                    existing_payment.transaction = transaction_obj

                if is_prize:
                    if not existing_payment.mpesa_code:
                        existing_payment.mpesa_code = "PRIZE-WINNINGS"
                    elif "PRIZE" not in existing_payment.mpesa_code:
                        existing_payment.mpesa_code = f"{existing_payment.mpesa_code} / PRIZE"
                else:
                    if mpesa_code:
                        if existing_payment.mpesa_code and "PRIZE" in existing_payment.mpesa_code:
                            if mpesa_code not in existing_payment.mpesa_code:
                                existing_payment.mpesa_code = f"PRIZE / {mpesa_code}"
                        elif existing_payment.mpesa_code and mpesa_code not in existing_payment.mpesa_code:
                            existing_payment.mpesa_code = f"{existing_payment.mpesa_code}, {mpesa_code}"
                        elif not existing_payment.mpesa_code:
                            existing_payment.mpesa_code = mpesa_code

                if notes:
                    existing_payment.notes = f"{existing_payment.notes}; {notes}".strip('; ')

                existing_payment.verified = verified

                _record_allocation_and_payout(
                    transaction_obj=transaction_obj,
                    payment=existing_payment,
                    amount=allocating,
                    allocation_type='CONTRIBUTION',
                    is_prize=is_prize,
                    timestamp=timestamp,
                )
                existing_payment.save()
                target_payment = existing_payment
                created_payments.append(existing_payment)
            else:
                if is_prize:
                    ref_code = "PRIZE-WINNINGS"
                    custom_notes = notes or "Funded via tournament prize winnings"
                else:
                    ref_suffix = " (Carryover)" if not is_first and mpesa_code else ""
                    ref_code = f"{mpesa_code}{ref_suffix}" if mpesa_code else None
                    custom_notes = notes or (f"Payment for GW {gw.number}" if is_first else f"Auto carryover payment for GW {gw.number}")

                new_payment = Payment.objects.create(
                    transaction=transaction_obj,
                    member=member,
                    gameweek=gw,
                    amount_paid=allocating,
                    timestamp_received=timestamp,
                    mpesa_code=ref_code,
                    verified=verified,
                    notes=custom_notes
                )
                _record_allocation_and_payout(
                    transaction_obj=transaction_obj,
                    payment=new_payment,
                    amount=allocating,
                    allocation_type='CONTRIBUTION',
                    is_prize=is_prize,
                    timestamp=timestamp,
                )
                target_payment = new_payment
                created_payments.append(new_payment)

            remaining_balance -= allocating

            # Settle late fine on this gameweek if applicable BEFORE rolling over to next gameweek!
            if target_payment:
                fine_pay = _settle_payment_fine(
                    transaction_obj=transaction_obj,
                    payment=target_payment,
                    remaining_balance=remaining_balance,
                    is_prize=is_prize,
                    timestamp=timestamp,
                )
                if fine_pay > Decimal('0.00'):
                    remaining_balance -= fine_pay

        if create_audit_log:
            source_desc = "prize winnings" if is_prize else f"payment of Ksh. {total_amount}"
            start_gw_num = first_allocated_gw.number if first_allocated_gw else (candidate_gws[0].number if candidate_gws else 1)
            AuditLog.objects.create(
                action='PAYMENT_CREATED',
                description=f"Processed {source_desc} for {member.manager_name} (Tx #{transaction_obj.id}). Allocated Ksh. {total_amount_dec - remaining_balance:,.2f} across {len(created_payments)} gameweeks starting GW {start_gw_num}.",
                performed_by='Treasurer'
            )

    return created_payments


def delete_payment_transaction(tx: PaymentTransaction):
    """
    Safely and reversibly deletes a PaymentTransaction:
    1. Removes linked PrizePayout records if it was a PRIZE_ROLLOVER, restoring available prize balance.
    2. Groups linked allocations by payment and cleanly deducts contributions and reverses fine settlements.
    3. Deletes tx itself.
    """
    with transaction.atomic():
        # Clean up any PrizePayout records tied to this transaction
        PrizePayout.objects.filter(transaction=tx).delete()
        if tx.transaction_type == 'PRIZE_ROLLOVER':
            for alloc in tx.allocation_records.all():
                PrizePayout.objects.filter(
                    transaction__isnull=True,
                    member=tx.member,
                    gameweek=alloc.payment.gameweek,
                    payout_method='REINVESTED'
                ).delete()

        # Group allocations by payment to avoid in-memory ORM field overwrites
        payment_allocs = {}
        for alloc in tx.allocation_records.select_related('payment').all():
            payment_allocs.setdefault(alloc.payment, []).append(alloc)

        for p, alloc_list in payment_allocs.items():
            contrib_deduct = Decimal('0.00')
            fine_reverted = False

            for alloc in alloc_list:
                if alloc.allocation_type in ('LATE_FINE', 'FINE'):
                    fine_reverted = True
                else:
                    contrib_deduct += alloc.amount
                alloc.delete()

            p.amount_paid = max(Decimal('0.00'), p.amount_paid - contrib_deduct)

            remaining_allocs = p.allocation_records.exclude(transaction=tx).select_related('transaction')
            remaining_contrib_allocs = [a for a in remaining_allocs if a.allocation_type == 'CONTRIBUTION']
            remaining_fine_sum = sum(
                (a.amount for a in remaining_allocs if a.allocation_type in ('LATE_FINE', 'FINE')),
                Decimal('0.00')
            )

            if fine_reverted:
                p.fine_paid = (remaining_fine_sum >= p.late_fine_amount and p.late_fine_amount > Decimal('0.00'))

            if remaining_contrib_allocs:
                p.timestamp_received = max(a.transaction.timestamp_received for a in remaining_contrib_allocs)

            has_active_fine = bool(p.is_late and not p.is_fine_waived and p.late_fine_amount > Decimal('0.00') and p.fine_paid)
            if p.amount_paid <= Decimal('0.00') and not has_active_fine and remaining_fine_sum <= Decimal('0.00'):
                p.delete()
            else:
                if remaining_allocs.exists():
                    p.transaction = remaining_allocs.first().transaction
                    codes = []
                    for r_alloc in remaining_allocs:
                        r_tx = r_alloc.transaction
                        if r_tx:
                            if r_tx.transaction_type == 'PRIZE_ROLLOVER':
                                if 'PRIZE' not in codes and 'PRIZE-WINNINGS' not in codes:
                                    codes.append('PRIZE')
                            elif r_tx.mpesa_code and r_tx.mpesa_code not in codes:
                                codes.append(r_tx.mpesa_code)
                    if codes:
                        if len(codes) == 1 and codes[0] == 'PRIZE':
                            p.mpesa_code = 'PRIZE-WINNINGS'
                        else:
                            p.mpesa_code = ' / '.join(codes)
                else:
                    p.transaction = None
                p.save()

        tx.delete()


def delete_gameweek_payment(payment: Payment):
    """
    Safely and reversibly deletes a specific Gameweek Payment:
    1. Removes linked PrizePayout(REINVESTED) records for this member and gameweek.
    2. Removes linked TransactionAllocation records.
    3. Updates parent PaymentTransactions: if a transaction has no other allocations, removes it,
       or reduces its amount.
    4. Deletes payment itself.
    """
    with transaction.atomic():
        member = payment.member
        gw = payment.gameweek

        # Remove reinvested prize payout for this gameweek if any
        PrizePayout.objects.filter(
            member=member,
            gameweek=gw,
            payout_method='REINVESTED'
        ).delete()

        transactions_to_check = set()
        for alloc in payment.allocation_records.select_related('transaction').all():
            transactions_to_check.add(alloc.transaction)
            alloc.delete()

        payment.delete()

        for tx in transactions_to_check:
            remaining_count = tx.allocation_records.count()
            if remaining_count == 0:
                tx.delete()
            else:
                new_amount = tx.allocation_records.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
                tx.amount = new_amount
                tx.save(update_fields=['amount'])


def process_bulk_payment_carryover(member: Member, start_gw: Gameweek, total_amount: Decimal, timestamp=None, mpesa_code=None, notes=None) -> list:
    """
    Processes a lump-sum or rollover payment (e.g., Ksh. 300, 600, 1500) and automatically distributes it
    in Ksh. 150 increments to the starting gameweek and subsequent unpaid gameweeks in sequential order.
    Returns the list of created / updated Payment records.
    """
    return allocate_payment_with_rollover(
        member=member,
        start_gw=start_gw,
        total_amount=total_amount,
        timestamp=timestamp,
        mpesa_code=mpesa_code,
        notes=notes,
        verified=True,
        is_prize=False
    )


def apply_winnings_to_future_gameweeks(member: Member, amount_to_apply: Decimal, start_gw_number=None, timestamp=None) -> list:
    """
    Applies a manager's cash prize winnings to cater for future unpaid gameweeks.
    Marks contributions with 'PRIZE-WINNINGS' and tracks reinvestments in PrizePayout.
    """
    if amount_to_apply <= Decimal('0.00'):
        raise ValueError("Rollover amount must be greater than Ksh. 0.00.")

    available = get_member_available_prize_balance(member)
    if amount_to_apply > available:
        raise ValueError(f"Cannot apply Ksh. {amount_to_apply}. Only Ksh. {available} available in prize winnings.")

    start_gw = None
    if start_gw_number:
        start_gw = Gameweek.objects.filter(number=start_gw_number).first()
    else:
        # Find earliest unpaid/partial GW
        standard_rate = Decimal('150.00')
        min_gw = getattr(member, 'joined_gameweek', 1)
        for gw in Gameweek.objects.filter(number__gte=min_gw).order_by('number'):
            p = Payment.objects.filter(member=member, gameweek=gw).first()
            if not p or p.amount_paid < standard_rate:
                start_gw = gw
                break

    return allocate_payment_with_rollover(
        member=member,
        start_gw=start_gw,
        total_amount=amount_to_apply,
        timestamp=timestamp,
        verified=True,
        is_prize=True
    )


def audit_and_fix_neglected_fines(member: Member = None) -> list:
    """
    Audits members for neglected late fines:
    A gameweek payment where is_late=True and not fine_paid (non-waived),
    while the member has contribution funds allocated to future/advance gameweeks.

    Rebalances by transferring the required fine amount (typically Ksh. 50.00)
    from the member's furthest advance contribution allocation back to settle
    the neglected late fine.

    Returns a list of dicts describing each repair performed.
    """
    repairs = []
    payments_qs = Payment.objects.filter(
        verified=True,
        is_late=True,
        fine_paid=False,
        fine_waived=False,
        late_fine_amount__gt=Decimal('0.00'),
    ).exclude(gameweek__number__in=WAIVED_FINE_GAMEWEEKS).order_by('member_id', 'gameweek__number')

    if member:
        payments_qs = payments_qs.filter(member=member)

    with transaction.atomic():
        for late_p in payments_qs:
            if late_p.is_fine_waived or late_p.gameweek.number < getattr(late_p.member, 'joined_gameweek', 1):
                continue
            if not late_p.check_is_late():
                continue
            fine_needed = late_p.fine_balance_due
            if fine_needed <= Decimal('0.00'):
                continue

            # Look for contribution allocations on gameweeks ahead of this late payment
            advance_allocs = list(
                TransactionAllocation.objects.filter(
                    payment__member=late_p.member,
                    payment__gameweek__number__gt=late_p.gameweek.number,
                    allocation_type='CONTRIBUTION',
                    amount__gt=Decimal('0.00')
                ).select_related('payment__gameweek', 'transaction').order_by(
                    '-payment__gameweek__number', '-id'
                )
            )

            if not advance_allocs:
                continue

            # Prioritize allocations belonging to the same transaction as late_p (if linked)
            if late_p.transaction_id:
                advance_allocs.sort(
                    key=lambda a: (a.transaction_id == late_p.transaction_id, a.payment.gameweek.number),
                    reverse=True
                )

            remaining_needed = fine_needed
            for alloc in advance_allocs:
                if remaining_needed <= Decimal('0.00'):
                    break

                deduct_amt = min(remaining_needed, alloc.amount)
                donor_payment = alloc.payment
                donor_gw_num = donor_payment.gameweek.number
                donor_tx = alloc.transaction

                # Deduct from advance allocation
                alloc.amount -= deduct_amt
                if alloc.amount <= Decimal('0.00'):
                    alloc.delete()
                else:
                    alloc.save(update_fields=['amount'])

                # Deduct from donor gameweek payment
                donor_payment.amount_paid -= deduct_amt
                if donor_payment.amount_paid <= Decimal('0.00') and not donor_payment.allocation_records.exists() and not donor_payment.is_late:
                    donor_payment.delete()
                else:
                    donor_payment.save(update_fields=['amount_paid'])

                # If donor transaction was a PRIZE_ROLLOVER, adjust PrizePayout
                if donor_tx and donor_tx.transaction_type == 'PRIZE_ROLLOVER':
                    payout = PrizePayout.objects.filter(
                        transaction=donor_tx,
                        gameweek=donor_payment.gameweek,
                        payout_method='REINVESTED'
                    ).first()
                    if payout:
                        if payout.amount > deduct_amt:
                            payout.amount -= deduct_amt
                            payout.save(update_fields=['amount'])
                        else:
                            payout.delete()

                # Create LATE_FINE allocation on the late payment
                TransactionAllocation.objects.create(
                    transaction=donor_tx,
                    payment=late_p,
                    amount=deduct_amt,
                    allocation_type='LATE_FINE'
                )

                if donor_tx and donor_tx.transaction_type == 'PRIZE_ROLLOVER':
                    PrizePayout.objects.create(
                        member=late_p.member,
                        gameweek=late_p.gameweek,
                        transaction=donor_tx,
                        amount=deduct_amt,
                        payout_method='REINVESTED',
                        notes=f"Reinvested prize into GW {late_p.gameweek.number} late fine",
                        disbursed_at=late_p.timestamp_received
                    )

                remaining_needed -= deduct_amt
                repairs.append({
                    'member': late_p.member.manager_name,
                    'late_gw': late_p.gameweek.number,
                    'donor_gw': donor_gw_num,
                    'amount': deduct_amt,
                    'tx_id': donor_tx.id if donor_tx else None
                })

            if remaining_needed <= Decimal('0.00'):
                late_p.fine_paid = True
                late_p.save(update_fields=['fine_paid'])

    return repairs

