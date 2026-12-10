from decimal import Decimal
import pytz
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from league.models import Member, Gameweek, GameweekResult
from treasury.models import (
    Payment,
    PaymentTransaction,
    TransactionAllocation,
    PrizePayout,
    MemberGameweekExemption,
    AuditLog,
    WAIVED_FINE_GAMEWEEKS,
    is_prize_rollover_transaction,
)

EAT_TZ = pytz.timezone('Africa/Nairobi')
STANDARD_CONTRIBUTION = Decimal('150.00')
STANDARD_LATE_FINE = Decimal('50.00')


def _format_eat(dt) -> str:
    if not dt:
        return "N/A"
    if timezone.is_naive(dt):
        dt = pytz.UTC.localize(dt)
    return dt.astimezone(EAT_TZ).strftime('%d %b %Y, %H:%M EAT')


def _format_ksh_short(amount: Decimal) -> str:
    val = Decimal(str(amount or '0.00')).quantize(Decimal('0.01'))
    if val == val.to_integral_value():
        return f"Ksh. {int(val):,}"
    return f"Ksh. {val:,.2f}"


def _evaluate_contrib_lateness(payment, contrib_allocs, gw_start_time):
    """
    Evaluate contribution timestamps while exempting PRIZE_ROLLOVER contributions.
    Returns (late_by_ts, late_cash_ts, first_ts, last_contrib_ts, is_prize_only).
    """
    if contrib_allocs:
        first_ts = min(a.transaction.timestamp_received for a in contrib_allocs)
        last_contrib_ts = max(a.transaction.timestamp_received for a in contrib_allocs)
        non_prize_ts = [
            a.transaction.timestamp_received
            for a in contrib_allocs
            if a.transaction
            and not is_prize_rollover_transaction(a.transaction)
            and a.transaction.timestamp_received
        ]
        max_cash_ts = max(non_prize_ts) if non_prize_ts else None
        late_cash_ts = max_cash_ts if (max_cash_ts and gw_start_time and max_cash_ts > gw_start_time) else None
        is_prize_only = len(non_prize_ts) == 0
        return bool(late_cash_ts), late_cash_ts, first_ts, last_contrib_ts, is_prize_only

    first_ts = payment.timestamp_received
    last_contrib_ts = payment.timestamp_received
    is_prize_only = (
        is_prize_rollover_transaction(payment.transaction)
        if payment.transaction_id
        else ('PRIZE' in (payment.mpesa_code or '').upper())
    )
    late_cash_ts = (
        last_contrib_ts
        if (not is_prize_only and gw_start_time and last_contrib_ts and last_contrib_ts > gw_start_time)
        else None
    )
    return bool(late_cash_ts), late_cash_ts, first_ts, last_contrib_ts, is_prize_only


def compute_league_ledger(max_gws=38, target_member=None, as_of=None) -> dict:
    """
    Canonical Single Source of Truth for the Financial Ledger, Active GW Radar,
    Pot Calculator, Earnings Leaderboard, and Manager Payment Statements.

    Evaluates every (member, gameweek) chronologically from GW1 to max_gws using:
    - Actual TransactionAllocation records & parent PaymentTransaction timestamps
    - Official Gameweek start_time (deadline_time + 90m)
    - League-wide waivers (WAIVED_FINE_GAMEWEEKS), joined-GW pardons, and explicit
      MemberGameweekExemption / Payment.fine_waived waivers.
    """
    now = as_of or timezone.now()

    if target_member is not None:
        members = [target_member]
    else:
        members = list(Member.objects.filter(is_active=True).order_by('manager_name'))

    gameweeks = list(Gameweek.objects.all().order_by('number')[:max_gws])
    gw_ids = [g.id for g in gameweeks]
    member_ids = [m.id for m in members]

    payments = list(
        Payment.objects.filter(member_id__in=member_ids, gameweek_id__in=gw_ids, verified=True)
        .select_related('gameweek', 'member', 'transaction')
    )
    payment_map = {(p.member_id, p.gameweek_id): p for p in payments}
    payment_ids = [p.id for p in payments]

    allocations = list(
        TransactionAllocation.objects.filter(payment_id__in=payment_ids, transaction__verified=True)
        .select_related('transaction', 'payment')
        .order_by('transaction__timestamp_received', 'id')
    )
    allocs_by_payment = {}
    for a in allocations:
        allocs_by_payment.setdefault(a.payment_id, []).append(a)

    exemptions = list(
        MemberGameweekExemption.objects.filter(
            member_id__in=member_ids, gameweek_id__in=gw_ids, is_active=True
        ).select_related('gameweek', 'member')
    )
    exemption_map = {(e.member_id, e.gameweek_id): e for e in exemptions}

    results = list(
        GameweekResult.objects.filter(member_id__in=member_ids, gameweek_id__in=gw_ids)
        .select_related('gameweek', 'member')
    )
    result_map = {(r.member_id, r.gameweek_id): r for r in results}

    # Determine next upcoming (unstarted) GW for "Pending Next GW" summary
    next_upcoming_gw = next(
        (
            g for g in gameweeks
            if not (g.status in ['active', 'finalizing', 'finished'] or (g.start_time and now >= g.start_time))
        ),
        None
    )

    col_totals = {}
    for gw in gameweeks:
        gw_started = (gw.status in ['active', 'finalizing', 'finished']) or bool(gw.start_time and now >= gw.start_time)
        col_totals[gw.id] = {
            'gw': gw,
            'gw_started': gw_started,
            'is_waived': gw.number in WAIVED_FINE_GAMEWEEKS,
            'expected_charge': Decimal('0.00'),
            'total_collected': Decimal('0.00'),        # Contributions collected
            'total_fines_paid': Decimal('0.00'),       # Fines actually paid
            'total_fines_unpaid': Decimal('0.00'),     # Fines unpaid
            'total_fines': Decimal('0.00'),            # Total fines incurred (paid + unpaid)
            'total_fines_waived': Decimal('0.00'),     # Fines waived (would have applied)
            'total_due': Decimal('0.00'),              # Matrix cell balance_due sum
            'total_overdue': Decimal('0.00'),          # Strictly overdue (started GWs)
            'total_prizes': Decimal('0.00'),
            'paid_count': 0,
            'partial_count': 0,
            'late_count': 0,
            'unpaid_count': 0,
            'pardoned_count': 0,
            'expected_count': 0,
        }

    member_rows = []

    for member in members:
        joined_gw = getattr(member, 'joined_gameweek', 1)
        cells = []
        row_contrib_paid = Decimal('0.00')
        row_fines_paid = Decimal('0.00')
        row_fines_unpaid = Decimal('0.00')
        row_fines_incurred = Decimal('0.00')
        row_fines_waived = Decimal('0.00')
        row_overdue_contrib = Decimal('0.00')
        row_overdue_total = Decimal('0.00')
        row_advance_credit = Decimal('0.00')
        row_next_gw_due = Decimal('0.00')
        row_total_charged_to_date = Decimal('0.00')
        row_total_prizes = Decimal('0.00')
        row_balance_due_sum = Decimal('0.00')
        row_unpaid_count = 0
        row_late_count = 0
        row_waived_count = 0
        row_pardoned_count = 0

        running_charged = Decimal('0.00')
        running_paid = Decimal('0.00')

        for gw in gameweeks:
            payment = payment_map.get((member.id, gw.id))
            gw_res = result_map.get((member.id, gw.id))
            exemption = exemption_map.get((member.id, gw.id))

            gw_started = (gw.status in ['active', 'finalizing', 'finished']) or bool(gw.start_time and now >= gw.start_time)
            is_joined_pardon = gw.number < joined_gw
            is_gw_pardon = is_joined_pardon or bool(exemption and exemption.exemption_type == 'GW_PARDON')
            is_gw_waived = gw.number in WAIVED_FINE_GAMEWEEKS
            is_manual_fine_waived = bool(
                (payment and payment.fine_waived)
                or (exemption and exemption.exemption_type == 'FINE_WAIVER')
            )
            is_fine_waived = is_gw_waived or is_manual_fine_waived

            if is_joined_pardon:
                pardon_or_waiver_reason = f"Joined in GW {joined_gw} (Pardon)"
            elif exemption and exemption.exemption_type == 'GW_PARDON':
                pardon_or_waiver_reason = exemption.reason or "Gameweek Pardon"
            elif is_gw_waived:
                pardon_or_waiver_reason = {
                    1: "GW 1 Season Kickoff Waiver",
                    2: "GW 2 Setup Period Waiver",
                    19: "GW 19 Mid-Season Holiday Waiver",
                    38: "GW 38 Season Finale Waiver",
                }.get(gw.number, "League Fine Waiver")
            elif is_manual_fine_waived:
                pardon_or_waiver_reason = (
                    (payment.fine_waived_reason if payment and payment.fine_waived_reason else "")
                    or (exemption.reason if exemption and exemption.reason else "")
                    or "Committee Fine Waiver"
                )
            else:
                pardon_or_waiver_reason = ""

            prize_won = Decimal(str(gw_res.gw_prize_won)) if gw_res else Decimal('0.00')
            net_points = gw_res.net_points if gw_res else 0
            row_total_prizes += prize_won
            col_totals[gw.id]['total_prizes'] += prize_won

            base_charge = Decimal('0.00') if is_gw_pardon else STANDARD_CONTRIBUTION

            p_allocs = allocs_by_payment.get(payment.id, []) if payment else []
            contrib_allocs = [a for a in p_allocs if a.allocation_type == 'CONTRIBUTION']
            fine_allocs = [a for a in p_allocs if a.allocation_type in ('LATE_FINE', 'FINE')]

            tx_events = []
            if payment:
                if p_allocs:
                    for a in p_allocs:
                        tx = a.transaction
                        tx_is_late_contrib = bool(
                            a.allocation_type == 'CONTRIBUTION'
                            and not is_prize_rollover_transaction(tx)
                            and not is_gw_pardon
                            and not is_fine_waived
                            and gw.start_time
                            and tx.timestamp_received
                            and tx.timestamp_received > gw.start_time
                        )
                        tx_events.append({
                            'tx_id': tx.id,
                            'allocation_type': a.allocation_type,
                            'amount': a.amount,
                            'timestamp': tx.timestamp_received,
                            'timestamp_eat': _format_eat(tx.timestamp_received),
                            'mpesa_code': tx.mpesa_code or ('PRIZE-WINNINGS' if tx.transaction_type == 'PRIZE_ROLLOVER' else '-'),
                            'transaction_type': tx.transaction_type,
                            'is_late_event': tx_is_late_contrib or a.allocation_type in ('LATE_FINE', 'FINE'),
                        })
                else:
                    tx_type_fallback = (
                        payment.transaction.transaction_type
                        if payment.transaction
                        else ('PRIZE_ROLLOVER' if 'PRIZE' in (payment.mpesa_code or '').upper() else 'MPESA')
                    )
                    tx_events.append({
                        'tx_id': payment.transaction_id,
                        'allocation_type': 'CONTRIBUTION',
                        'amount': min(payment.amount_paid, STANDARD_CONTRIBUTION),
                        'timestamp': payment.timestamp_received,
                        'timestamp_eat': _format_eat(payment.timestamp_received),
                        'mpesa_code': payment.mpesa_code or '-',
                        'transaction_type': tx_type_fallback,
                        'is_late_event': bool(payment.is_late and not is_fine_waived and tx_type_fallback != 'PRIZE_ROLLOVER'),
                    })

            if is_gw_pardon:
                contrib_paid = Decimal('0.00')
                fine_applied = Decimal('0.00')
                fine_paid_amt = Decimal('0.00')
                fine_unpaid_amt = Decimal('0.00')
                fine_waived_amt = Decimal('0.00')
                fine_status = 'PARDONED'
                fine_reason = pardon_or_waiver_reason
                is_late_payment = False
                first_ts = None
                last_contrib_ts = None
                status = 'PARDON'
                balance_due = Decimal('0.00')
                contrib_remaining = Decimal('0.00')
                overdue_contrib = Decimal('0.00')
                overdue_total = Decimal('0.00')
                row_pardoned_count += 1
                col_totals[gw.id]['pardoned_count'] += 1
            else:
                col_totals[gw.id]['expected_count'] += 1
                if gw_started:
                    col_totals[gw.id]['expected_charge'] += base_charge

                late_cash_ts = None
                if payment:
                    contrib_paid = min(payment.amount_paid, STANDARD_CONTRIBUTION)
                    late_by_ts, late_cash_ts, first_ts, last_contrib_ts, is_prize_only = _evaluate_contrib_lateness(
                        payment, contrib_allocs, gw.start_time
                    )
                    if not p_allocs and payment.is_late and not is_prize_only:
                        late_by_ts = True
                else:
                    contrib_paid = Decimal('0.00')
                    first_ts = None
                    last_contrib_ts = None
                    late_by_ts = False

                contrib_remaining = max(Decimal('0.00'), base_charge - contrib_paid)
                defaulted_at_kickoff = gw_started and (contrib_paid < base_charge)
                has_late_violation = late_by_ts or defaulted_at_kickoff

                if has_late_violation and is_fine_waived:
                    fine_applied = Decimal('0.00')
                    fine_paid_amt = Decimal('0.00')
                    fine_unpaid_amt = Decimal('0.00')
                    fine_waived_amt = STANDARD_LATE_FINE
                    fine_status = 'WAIVED'
                    fine_reason = pardon_or_waiver_reason
                    is_late_payment = False
                    row_waived_count += 1
                elif has_late_violation:
                    is_late_payment = True
                    fine_applied = (
                        payment.late_fine_amount
                        if (payment and payment.late_fine_amount > Decimal('0.00'))
                        else STANDARD_LATE_FINE
                    )
                    fine_waived_amt = Decimal('0.00')

                    if fine_allocs:
                        raw_fine_paid = sum(a.amount for a in fine_allocs)
                    elif payment and payment.fine_paid:
                        raw_fine_paid = fine_applied
                    elif payment and not p_allocs and payment.amount_paid > STANDARD_CONTRIBUTION:
                        raw_fine_paid = min(fine_applied, payment.amount_paid - STANDARD_CONTRIBUTION)
                    else:
                        raw_fine_paid = Decimal('0.00')

                    fine_paid_amt = min(fine_applied, raw_fine_paid)
                    fine_unpaid_amt = max(Decimal('0.00'), fine_applied - fine_paid_amt)
                    fine_status = 'PAID' if fine_unpaid_amt == Decimal('0.00') else 'UNPAID'

                    if late_by_ts and (late_cash_ts or last_contrib_ts):
                        ts_for_reason = late_cash_ts or last_contrib_ts
                        fine_reason = (
                            f"Paid {_format_eat(ts_for_reason)} after GW {gw.number} kickoff "
                            f"({_format_eat(gw.start_time)})"
                        )
                    else:
                        fine_reason = f"Incomplete balance at GW {gw.number} kickoff ({_format_eat(gw.start_time)})"
                else:
                    is_late_payment = False
                    fine_applied = Decimal('0.00')
                    fine_paid_amt = Decimal('0.00')
                    fine_unpaid_amt = Decimal('0.00')
                    fine_waived_amt = Decimal('0.00')
                    fine_status = 'WAIVED_ELIGIBLE' if is_fine_waived else 'NONE'
                    fine_reason = pardon_or_waiver_reason if is_fine_waived else ""

                overdue_contrib = contrib_remaining if gw_started else Decimal('0.00')
                overdue_total = overdue_contrib + fine_unpaid_amt

                if payment:
                    if contrib_paid >= base_charge:
                        if is_late_payment:
                            if fine_unpaid_amt == Decimal('0.00'):
                                status = 'PAID_LATE_CLEARED'
                            else:
                                status = 'LATE'
                            row_late_count += 1
                            col_totals[gw.id]['late_count'] += 1
                            col_totals[gw.id]['paid_count'] += 1
                        else:
                            status = 'PAID'
                            col_totals[gw.id]['paid_count'] += 1
                    else:
                        status = 'PARTIAL'
                        col_totals[gw.id]['partial_count'] += 1
                        if is_late_payment:
                            row_late_count += 1
                            col_totals[gw.id]['late_count'] += 1
                    balance_due = contrib_remaining + fine_unpaid_amt
                else:
                    if gw_started:
                        status = 'UNPAID'
                        balance_due = contrib_remaining + fine_unpaid_amt
                        row_unpaid_count += 1
                        col_totals[gw.id]['unpaid_count'] += 1
                    else:
                        status = 'UPCOMING'
                        balance_due = Decimal('0.00')

                row_contrib_paid += contrib_paid
                row_fines_paid += fine_paid_amt
                row_fines_unpaid += fine_unpaid_amt
                row_fines_incurred += fine_applied
                row_fines_waived += fine_waived_amt
                row_overdue_contrib += overdue_contrib
                row_overdue_total += overdue_total
                row_balance_due_sum += balance_due

                if not gw_started:
                    row_advance_credit += contrib_paid
                if next_upcoming_gw and gw.id == next_upcoming_gw.id:
                    row_next_gw_due = contrib_remaining

                col_totals[gw.id]['total_collected'] += contrib_paid
                col_totals[gw.id]['total_fines_paid'] += fine_paid_amt
                col_totals[gw.id]['total_fines_unpaid'] += fine_unpaid_amt
                col_totals[gw.id]['total_fines'] += fine_applied
                col_totals[gw.id]['total_fines_waived'] += fine_waived_amt
                col_totals[gw.id]['total_due'] += balance_due
                col_totals[gw.id]['total_overdue'] += overdue_total
                if gw_started:
                    col_totals[gw.id]['expected_charge'] += fine_applied

            gw_charge_now = (base_charge + fine_applied) if (gw_started and not is_gw_pardon) else Decimal('0.00')
            gw_paid_total = contrib_paid + fine_paid_amt
            if gw_started and not is_gw_pardon:
                row_total_charged_to_date += gw_charge_now

            running_charged += gw_charge_now
            running_paid += gw_paid_total
            running_balance = running_paid - running_charged  # + = credit, - = debt

            cell = {
                'gw': gw,
                'gw_number': gw.number,
                'gw_id': gw.id,
                'gw_started': gw_started,
                'is_due': gw_started and not is_gw_pardon,
                'is_pardoned': is_gw_pardon,
                'is_waived': is_fine_waived,
                'is_gw_waived': is_gw_waived,
                'is_manual_waived': is_manual_fine_waived,
                'waiver_or_pardon_reason': pardon_or_waiver_reason,
                'status': status,
                'payment': payment,
                'gw_result': gw_res,
                'base_charge': base_charge,
                'amount_paid': contrib_paid,
                'contrib_remaining': contrib_remaining,
                'balance_due': balance_due,
                'overdue_contrib': overdue_contrib,
                'overdue_total': overdue_total,
                'late_fine': fine_applied,
                'fine_applied': fine_applied,
                'fine_paid_amount': fine_paid_amt,
                'fine_unpaid_amount': fine_unpaid_amt,
                'fine_waived_amount': fine_waived_amt,
                'fine_status': fine_status,
                'fine_reason': fine_reason,
                'fine_paid': (fine_status == 'PAID') if is_late_payment else False,
                'prize_won': prize_won,
                'net_points': net_points,
                'is_late': is_late_payment,
                'mpesa_code': payment.mpesa_code if payment else None,
                'timestamp': last_contrib_ts,
                'first_timestamp': first_ts,
                'timestamp_eat': _format_eat(last_contrib_ts) if last_contrib_ts else None,
                'gw_start_eat': _format_eat(gw.start_time) if gw.start_time else None,
                'funding_breakdown': payment.funding_breakdown if payment else None,
                'tx_events': tx_events,
                'gw_charge': gw_charge_now,
                'gw_paid_total': gw_paid_total,
                'running_charged': running_charged,
                'running_paid': running_paid,
                'running_balance': running_balance,
                'is_advance': (not gw_started and contrib_paid > Decimal('0.00')),
            }
            cells.append(cell)

        total_outflow = row_contrib_paid + row_fines_paid
        net_pl = row_total_prizes - row_contrib_paid - row_fines_incurred
        cash_net_pl = row_total_prizes - total_outflow
        net_position = row_advance_credit - row_overdue_total

        member_rows.append({
            'member': member,
            'cells': cells,
            'total_paid': row_contrib_paid,
            'total_fines_paid': row_fines_paid,
            'total_fines_unpaid': row_fines_unpaid,
            'total_fines': row_fines_incurred,
            'total_fines_waived': row_fines_waived,
            'total_outflow': total_outflow,
            'total_charged_to_date': row_total_charged_to_date,
            'overdue_contrib': row_overdue_contrib,
            'overdue_due': row_overdue_total,
            'next_gw_due': row_next_gw_due,
            'advance_credit': row_advance_credit,
            'net_position': net_position,
            'total_due': row_balance_due_sum,
            'total_prizes': row_total_prizes,
            'net_pl': net_pl,
            'cash_net_pl': cash_net_pl,
            'unpaid_count': row_unpaid_count,
            'late_count': row_late_count,
            'waived_count': row_waived_count,
            'pardoned_count': row_pardoned_count,
        })

    column_summaries = [col_totals[gw.id] for gw in gameweeks]
    grand_total_collected = sum((c['total_collected'] for c in column_summaries), Decimal('0.00'))
    grand_total_fines_paid = sum((c['total_fines_paid'] for c in column_summaries), Decimal('0.00'))
    grand_total_fines_unpaid = sum((c['total_fines_unpaid'] for c in column_summaries), Decimal('0.00'))
    grand_total_fines = sum((c['total_fines'] for c in column_summaries), Decimal('0.00'))
    grand_total_fines_waived = sum((c['total_fines_waived'] for c in column_summaries), Decimal('0.00'))
    grand_total_due = sum((c['total_due'] for c in column_summaries), Decimal('0.00'))
    grand_total_overdue = sum((c['total_overdue'] for c in column_summaries), Decimal('0.00'))
    grand_total_prizes = sum((c['total_prizes'] for c in column_summaries), Decimal('0.00'))
    grand_total_advance = sum((r['advance_credit'] for r in member_rows), Decimal('0.00'))

    return {
        'members': members,
        'gameweeks': gameweeks,
        'next_upcoming_gw': next_upcoming_gw,
        'rows': member_rows,
        'column_summaries': column_summaries,
        'grand_total_collected': grand_total_collected,
        'grand_total_fines_paid': grand_total_fines_paid,
        'grand_total_fines_unpaid': grand_total_fines_unpaid,
        'grand_total_fines': grand_total_fines,
        'grand_total_fines_waived': grand_total_fines_waived,
        'grand_total_outflow': grand_total_collected + grand_total_fines_paid,
        'grand_total_due': grand_total_due,
        'grand_total_overdue': grand_total_overdue,
        'grand_total_advance': grand_total_advance,
        'grand_total_prizes': grand_total_prizes,
    }


def get_member_ledger_summary(member: Member, max_gws=38, as_of=None) -> dict:
    """
    Returns the canonical financial statement & GW-by-GW ledger for a single member.
    Guarantees 100% agreement between Financial Ledger and Manager Payment Statement.
    """
    ledger = compute_league_ledger(max_gws=max_gws, target_member=member, as_of=as_of)
    row = ledger['rows'][0]
    # Relevant GWs for display: all started GWs + any future GW with a payment/allocation/exemption
    relevant_cells = [
        c for c in row['cells']
        if c['gw_started'] or c['amount_paid'] > Decimal('0.00') or c['fine_applied'] > Decimal('0.00') or c['is_pardoned'] or c['is_manual_waived']
    ]
    # Include next upcoming GW too so manager sees upcoming payment status
    if ledger['next_upcoming_gw']:
        next_id = ledger['next_upcoming_gw'].id
        if not any(c['gw_id'] == next_id for c in relevant_cells):
            next_cell = next((c for c in row['cells'] if c['gw_id'] == next_id), None)
            if next_cell:
                relevant_cells.append(next_cell)
        relevant_cells.sort(key=lambda c: c['gw_number'])

    return {
        'summary': row,
        'cells': relevant_cells,
        'all_cells': row['cells'],
        'next_upcoming_gw': ledger['next_upcoming_gw'],
    }


def get_chronological_ledger_data(max_gws=38, member=None) -> dict:
    """
    Builds a chronological GW-by-GW summary AND chronological transaction audit trail
    for the Financial Ledger's transparent chronological view.
    """
    ledger = compute_league_ledger(max_gws=max_gws, target_member=member)

    gw_rows = []
    cum_charged = Decimal('0.00')
    cum_collected = Decimal('0.00')

    for idx, col in enumerate(ledger['column_summaries']):
        gw = col['gw']
        has_payments = col['total_collected'] > Decimal('0.00') or col['total_fines_paid'] > Decimal('0.00')
        if not col['gw_started'] and not has_payments and not (ledger['next_upcoming_gw'] and gw.id == ledger['next_upcoming_gw'].id):
            continue

        gw_cells = [r['cells'][idx] for r in ledger['rows']]
        defaulters = [
            {
                'member': r['member'],
                'cell': r['cells'][idx],
            }
            for r in ledger['rows']
            if r['cells'][idx]['overdue_total'] > Decimal('0.00')
        ]
        late_payers = [
            {
                'member': r['member'],
                'cell': r['cells'][idx],
            }
            for r in ledger['rows']
            if r['cells'][idx]['is_late']
        ]
        waived_or_pardoned = [
            {
                'member': r['member'],
                'cell': r['cells'][idx],
            }
            for r in ledger['rows']
            if r['cells'][idx]['is_pardoned'] or r['cells'][idx]['fine_status'] == 'WAIVED'
        ]

        gw_total_paid = col['total_collected'] + col['total_fines_paid']
        if col['gw_started']:
            cum_charged += col['expected_charge']
        cum_collected += gw_total_paid

        gw_rows.append({
            'gw': gw,
            'gw_started': col['gw_started'],
            'gw_start_eat': _format_eat(gw.start_time) if gw.start_time else 'TBD',
            'gw_deadline_eat': _format_eat(gw.deadline_time) if gw.deadline_time else 'TBD',
            'is_waived': col['is_waived'],
            'expected_count': col['expected_count'],
            'paid_count': col['paid_count'],
            'partial_count': col['partial_count'],
            'unpaid_count': col['unpaid_count'],
            'pardoned_count': col['pardoned_count'],
            'expected_charge': col['expected_charge'],
            'contrib_collected': col['total_collected'],
            'fines_paid': col['total_fines_paid'],
            'fines_unpaid': col['total_fines_unpaid'],
            'fines_incurred': col['total_fines'],
            'fines_waived': col['total_fines_waived'],
            'total_paid': gw_total_paid,
            'overdue_due': col['total_overdue'],
            'cum_charged': cum_charged,
            'cum_collected': cum_collected,
            'cum_net_balance': cum_collected - cum_charged,
            'defaulters': defaulters,
            'late_payers': late_payers,
            'waived_or_pardoned': waived_or_pardoned,
        })

    # Chronological transactions log with running member & league totals
    tx_qs = PaymentTransaction.objects.filter(verified=True).select_related('member', 'starting_gameweek').prefetch_related(
        'allocation_records__payment__gameweek'
    ).order_by('timestamp_received', 'id')
    if member is not None:
        tx_qs = tx_qs.filter(member=member)

    tx_timeline = []
    league_running_total = Decimal('0.00')
    member_running_totals = {}
    for tx in tx_qs:
        league_running_total += tx.amount
        m_running = member_running_totals.get(tx.member_id, Decimal('0.00')) + tx.amount
        member_running_totals[tx.member_id] = m_running

        allocs = list(
            tx.allocation_records.select_related('payment__gameweek').order_by('payment__gameweek__number', 'allocation_type', 'id')
        )
        alloc_details = []
        for a in allocs:
            g = a.payment.gameweek
            is_after_start = bool(
                not is_prize_rollover_transaction(tx)
                and g.start_time
                and tx.timestamp_received
                and tx.timestamp_received > g.start_time
            )
            is_gw_waived = g.number in WAIVED_FINE_GAMEWEEKS
            is_pardoned = g.number < getattr(tx.member, 'joined_gameweek', 1)
            alloc_details.append({
                'gw_number': g.number,
                'type': a.allocation_type,
                'amount': a.amount,
                'after_start': is_after_start,
                'waived': is_gw_waived or a.payment.fine_waived,
                'pardoned': is_pardoned,
            })

        tx_timeline.append({
            'tx': tx,
            'timestamp_eat': _format_eat(tx.timestamp_received),
            'allocs': alloc_details,
            'summary_text': tx.allocations_summary_text,
            'is_late': tx.is_late,
            'fines_settled': tx.fines_settled,
            'fines_triggered': tx.fines_triggered,
            'member_running_total': m_running,
            'league_running_total': league_running_total,
        })

    return {
        'gw_rows': gw_rows,
        'tx_timeline': tx_timeline,
        'ledger': ledger,
    }


def reconcile_financial_ledger(apply_changes=True, member=None, log_if_clean=False) -> dict:
    """
    Idempotent, chronologically ordered reconciliation engine from GW1 to latest GW.

    Preserves all historical PaymentTransaction records, waivers (WAIVED_FINE_GAMEWEEKS,
    Payment.fine_waived, MemberGameweekExemption), and pardons (joined_gameweek, GW_PARDON).
    Never deletes legitimate transactions and never reinstates waived/pardoned fines.

    Repairs:
    1. Normalizes legacy allocation_type='FINE' -> 'LATE_FINE'.
    2. Links orphan/mismatched PrizePayout(REINVESTED) records to their exact PRIZE_ROLLOVER transaction.
    3. Recomputes Payment.amount_paid, timestamp_received (max contrib timestamp), is_late,
       late_fine_amount, and fine_paid strictly from verified TransactionAllocations while
       preserving waivers & pardons.
    4. Runs audit_and_fix_neglected_fines() to rebalance any advance allocations sitting ahead
       of unpaid late fines.
    5. Validates GW1..latest invariants and reports any discrepancies.
    """
    from treasury.services.payment_allocation import (
        allocate_payment_with_rollover,
        audit_and_fix_neglected_fines,
    )

    repairs = []
    warnings = []

    def _run():
        # 1. Normalize legacy allocation_type='FINE' -> 'LATE_FINE'
        fine_allocs_qs = TransactionAllocation.objects.filter(allocation_type='FINE')
        if member is not None:
            fine_allocs_qs = fine_allocs_qs.filter(payment__member=member)
        for a in list(fine_allocs_qs.select_related('payment__member', 'payment__gameweek')):
            repairs.append(
                f"Normalized Alloc #{a.id} ({a.payment.member.manager_name} GW {a.payment.gameweek.number}) type 'FINE' -> 'LATE_FINE'"
            )
            if apply_changes:
                a.allocation_type = 'LATE_FINE'
                a.save(update_fields=['allocation_type'])

        # 2. Link orphan or mismatched REINVESTED PrizePayouts to exact PRIZE_ROLLOVER transaction
        payout_qs = PrizePayout.objects.filter(payout_method='REINVESTED').select_related('member', 'gameweek', 'transaction')
        if member is not None:
            payout_qs = payout_qs.filter(member=member)

        for pp in payout_qs:
            # Find matching PRIZE_ROLLOVER allocation for this (member, gameweek)
            candidate_allocs = list(
                TransactionAllocation.objects.filter(
                    transaction__member=pp.member,
                    transaction__transaction_type='PRIZE_ROLLOVER',
                    payment__gameweek=pp.gameweek,
                ).select_related('transaction')
            )
            if not candidate_allocs:
                continue

            # If pp.transaction already matches one of the candidate allocations with matching amount/timestamp, skip
            if pp.transaction_id and any(
                ca.transaction_id == pp.transaction_id and ca.amount == pp.amount
                for ca in candidate_allocs
            ):
                continue

            best = next(
                (
                    ca for ca in candidate_allocs
                    if ca.amount == pp.amount and abs((ca.transaction.timestamp_received - pp.disbursed_at).total_seconds()) < 5
                ),
                None
            ) or next(
                (ca for ca in candidate_allocs if ca.amount == pp.amount),
                None
            )
            if best and pp.transaction_id != best.transaction_id:
                repairs.append(
                    f"Linked PrizePayout #{pp.id} ({pp.member.manager_name} GW {pp.gameweek.number}, Ksh. {pp.amount}) -> Tx #{best.transaction_id}"
                )
                if apply_changes:
                    pp.transaction = best.transaction
                    pp.save(update_fields=['transaction'])

        # 3 & 4. Synchronize Payment fields from TransactionAllocations (preserving waivers & pardons),
        # rebalance any neglected fines against advance allocations, then re-verify synced fields.
        exemptions_by_key = {
            (e.member_id, e.gameweek_id): e
            for e in MemberGameweekExemption.objects.filter(is_active=True)
        }

        allowed_fine_by_payment_id = {}

        def _sync_payments_from_allocations(record_repairs: bool):
            payments_qs = Payment.objects.select_related('member', 'gameweek', 'transaction').order_by('member_id', 'gameweek__number')
            if member is not None:
                payments_qs = payments_qs.filter(member=member)

            for p in payments_qs:
                gw = p.gameweek
                m = p.member
                ex = exemptions_by_key.get((m.id, gw.id))
                is_gw_waived = gw.number in WAIVED_FINE_GAMEWEEKS
                is_joined_pardon = gw.number < getattr(m, 'joined_gameweek', 1)
                is_gw_pardon = is_joined_pardon or bool(ex and ex.exemption_type == 'GW_PARDON')
                is_manual_waived = bool(p.fine_waived or (ex and ex.exemption_type == 'FINE_WAIVER'))

                p_allocs = list(
                    p.allocation_records.filter(transaction__verified=True).select_related('transaction').order_by('transaction__timestamp_received', 'id')
                )
                contrib_allocs = [a for a in p_allocs if a.allocation_type == 'CONTRIBUTION']
                fine_allocs = [a for a in p_allocs if a.allocation_type in ('LATE_FINE', 'FINE')]

                update_fields = []

                if contrib_allocs:
                    alloc_contrib_sum = sum((a.amount for a in contrib_allocs), Decimal('0.00'))
                    if p.amount_paid != alloc_contrib_sum:
                        if record_repairs:
                            repairs.append(
                                f"Payment #{p.id} ({m.manager_name} GW {gw.number}) amount_paid {p.amount_paid} -> {alloc_contrib_sum}"
                            )
                        p.amount_paid = alloc_contrib_sum
                        update_fields.append('amount_paid')

                    latest_contrib_ts = max(a.transaction.timestamp_received for a in contrib_allocs)
                    if p.timestamp_received != latest_contrib_ts:
                        if record_repairs:
                            repairs.append(
                                f"Payment #{p.id} ({m.manager_name} GW {gw.number}) timestamp_received {p.timestamp_received} -> {latest_contrib_ts}"
                            )
                        p.timestamp_received = latest_contrib_ts
                        update_fields.append('timestamp_received')

                    if p.transaction_id is None:
                        p.transaction = contrib_allocs[0].transaction
                        update_fields.append('transaction')

                # Evaluate late/waiver/fine flags strictly preserving waivers, pardons, and prize rollovers
                if is_gw_waived or is_gw_pardon:
                    if p.is_late:
                        if record_repairs:
                            repairs.append(f"Payment #{p.id} ({m.manager_name} GW {gw.number}) cleared is_late on waived/pardoned GW")
                        p.is_late = False
                        update_fields.append('is_late')
                    if p.late_fine_amount != Decimal('0.00'):
                        if record_repairs:
                            repairs.append(f"Payment #{p.id} ({m.manager_name} GW {gw.number}) cleared fine_amount on waived/pardoned GW")
                        p.late_fine_amount = Decimal('0.00')
                        update_fields.append('late_fine_amount')
                    if not p.fine_waived:
                        if record_repairs:
                            repairs.append(f"Payment #{p.id} ({m.manager_name} GW {gw.number}) marked fine_waived=True")
                        p.fine_waived = True
                        update_fields.append('fine_waived')
                    if p.fine_paid:
                        if record_repairs:
                            repairs.append(f"Payment #{p.id} ({m.manager_name} GW {gw.number}) cleared misleading fine_paid=True on waived GW")
                        p.fine_paid = False
                        update_fields.append('fine_paid')
                    allowed_fine_by_payment_id[p.id] = Decimal('0.00')
                elif is_manual_waived:
                    if not p.fine_waived:
                        p.fine_waived = True
                        update_fields.append('fine_waived')
                    if p.late_fine_amount != Decimal('0.00'):
                        if record_repairs:
                            repairs.append(f"Payment #{p.id} ({m.manager_name} GW {gw.number}) preserved waiver -> fine_amount=0.00")
                        p.late_fine_amount = Decimal('0.00')
                        update_fields.append('late_fine_amount')
                    if p.fine_paid:
                        p.fine_paid = False
                        update_fields.append('fine_paid')
                    allowed_fine_by_payment_id[p.id] = Decimal('0.00')
                else:
                    calc_late, _, _, _, _ = _evaluate_contrib_lateness(p, contrib_allocs, gw.start_time)

                    if p.is_late != calc_late:
                        if record_repairs:
                            repairs.append(f"Payment #{p.id} ({m.manager_name} GW {gw.number}) is_late {p.is_late} -> {calc_late}")
                        p.is_late = calc_late
                        update_fields.append('is_late')

                    if p.is_late:
                        target_fine = p.late_fine_amount if p.late_fine_amount > Decimal('0.00') else STANDARD_LATE_FINE
                        if p.late_fine_amount != target_fine:
                            if record_repairs:
                                repairs.append(f"Payment #{p.id} ({m.manager_name} GW {gw.number}) late_fine_amount -> {target_fine}")
                            p.late_fine_amount = target_fine
                            update_fields.append('late_fine_amount')

                        if p_allocs:
                            fine_sum = sum((a.amount for a in fine_allocs), Decimal('0.00'))
                            calc_fine_paid = fine_sum >= p.late_fine_amount
                            if p.fine_paid != calc_fine_paid:
                                if record_repairs:
                                    repairs.append(f"Payment #{p.id} ({m.manager_name} GW {gw.number}) fine_paid {p.fine_paid} -> {calc_fine_paid}")
                                p.fine_paid = calc_fine_paid
                                update_fields.append('fine_paid')
                        allowed_fine_by_payment_id[p.id] = p.late_fine_amount
                    else:
                        if p.late_fine_amount != Decimal('0.00'):
                            if record_repairs:
                                repairs.append(f"Payment #{p.id} ({m.manager_name} GW {gw.number}) non-late fine_amount -> 0.00")
                            p.late_fine_amount = Decimal('0.00')
                            update_fields.append('late_fine_amount')
                        if p.fine_paid:
                            if record_repairs:
                                repairs.append(f"Payment #{p.id} ({m.manager_name} GW {gw.number}) non-late fine_paid -> False")
                            p.fine_paid = False
                            update_fields.append('fine_paid')
                        allowed_fine_by_payment_id[p.id] = Decimal('0.00')

                if apply_changes and update_fields:
                    Payment.objects.filter(pk=p.pk).update(**{f: getattr(p, f) for f in update_fields})

        _sync_payments_from_allocations(record_repairs=True)

        # 3b. Reverse erroneous LATE_FINE allocations (e.g. fines charged on PRIZE_ROLLOVER or waived GWs)
        # and reallocate the freed funds forward on each source transaction.
        erroneous_fine_payments = Payment.objects.filter(
            allocation_records__allocation_type__in=['LATE_FINE', 'FINE'],
            allocation_records__transaction__verified=True,
        ).distinct().select_related('member', 'gameweek').order_by('member_id', 'gameweek__number')
        if member is not None:
            erroneous_fine_payments = erroneous_fine_payments.filter(member=member)

        freed_by_tx = {}
        for p in list(erroneous_fine_payments):
            allowed_fine = allowed_fine_by_payment_id.get(p.id, Decimal('0.00'))
            fine_allocs = list(
                p.allocation_records.filter(
                    allocation_type__in=['LATE_FINE', 'FINE'],
                    transaction__verified=True,
                ).select_related('transaction').order_by('transaction__timestamp_received', 'id')
            )
            remaining_allowed = allowed_fine
            for alloc in fine_allocs:
                if alloc.amount <= remaining_allowed:
                    remaining_allowed -= alloc.amount
                    continue

                excess_amt = alloc.amount - remaining_allowed
                remaining_allowed = Decimal('0.00')
                tx = alloc.transaction
                repairs.append(
                    f"Reversed erroneous Ksh. {excess_amt:,.2f} fine allocation on "
                    f"{p.member.manager_name} GW {p.gameweek.number} (Tx #{tx.id}) and reallocated forward"
                )
                if not apply_changes:
                    continue

                if excess_amt >= alloc.amount:
                    alloc.delete()
                else:
                    alloc.amount -= excess_amt
                    alloc.save(update_fields=['amount'])

                if is_prize_rollover_transaction(tx):
                    rem = excess_amt
                    payout_candidates = list(
                        PrizePayout.objects.filter(
                            transaction=tx,
                            gameweek=p.gameweek,
                            payout_method='REINVESTED',
                        ).order_by('id')
                    )
                    # Prefer removing fine-tagged PrizePayout rows first
                    payout_candidates.sort(key=lambda pp: ('fine' not in (pp.notes or '').lower(), pp.id))
                    for pp in payout_candidates:
                        if rem <= Decimal('0.00'):
                            break
                        if pp.amount <= rem:
                            rem -= pp.amount
                            pp.delete()
                        else:
                            pp.amount -= rem
                            pp.save(update_fields=['amount'])
                            rem = Decimal('0.00')

                entry = freed_by_tx.get(tx.id)
                if entry:
                    freed_by_tx[tx.id] = (tx, entry[1] + excess_amt, min(entry[2], p.gameweek.number))
                else:
                    freed_by_tx[tx.id] = (tx, excess_amt, p.gameweek.number)

            if apply_changes and allowed_fine <= Decimal('0.00') and p.amount_paid <= Decimal('0.00') and not p.allocation_records.exists():
                p.delete()

        if apply_changes and freed_by_tx:
            for tx, freed_amt, min_gw_num in sorted(
                freed_by_tx.values(), key=lambda item: (item[0].timestamp_received, item[0].id)
            ):
                start_gw = Gameweek.objects.filter(number=min_gw_num).first()
                allocate_payment_with_rollover(
                    member=tx.member,
                    start_gw=start_gw,
                    total_amount=freed_amt,
                    timestamp=tx.timestamp_received,
                    mpesa_code=tx.mpesa_code,
                    verified=tx.verified,
                    is_prize=is_prize_rollover_transaction(tx),
                    transaction_obj=tx,
                    create_audit_log=False,
                )
                first_alloc = tx.allocation_records.select_related('payment__gameweek').order_by('payment__gameweek__number').first()
                if first_alloc and (
                    tx.starting_gameweek_id is None
                    or not tx.allocation_records.filter(payment__gameweek_id=tx.starting_gameweek_id).exists()
                ):
                    tx.starting_gameweek = first_alloc.payment.gameweek
                    tx.save(update_fields=['starting_gameweek'])
            _sync_payments_from_allocations(record_repairs=False)

        if apply_changes:
            neglected_repairs = audit_and_fix_neglected_fines(member=member)
            for nr in neglected_repairs:
                repairs.append(
                    f"Rebalanced Ksh. {nr['amount']:,.2f} from {nr['member']} GW {nr['donor_gw']} advance -> GW {nr['late_gw']} late fine"
                )
            if neglected_repairs:
                _sync_payments_from_allocations(record_repairs=False)

        # 5. Validate Transaction sums == Allocation sums
        tx_qs = PaymentTransaction.objects.filter(verified=True).prefetch_related('allocation_records')
        if member is not None:
            tx_qs = tx_qs.filter(member=member)
        for tx in tx_qs:
            alloc_sum = sum((a.amount for a in tx.allocation_records.all()), Decimal('0.00'))
            if alloc_sum != tx.amount:
                warnings.append(
                    f"Tx #{tx.id} ({tx.member.manager_name}, {tx.mpesa_code or tx.transaction_type}): tx.amount={tx.amount} != alloc_sum={alloc_sum}"
                )

        if apply_changes and (repairs or log_if_clean):
            AuditLog.objects.create(
                action='RECONCILIATION_RUN',
                description=(
                    f"Reconciled financial ledger ({len(repairs)} adjustments, {len(warnings)} warnings). "
                    + ("; ".join(repairs[:10]) if repairs else "All balances and timestamps verified clean.")
                ),
                performed_by='Reconciliation Engine'
            )

    if apply_changes:
        with transaction.atomic():
            _run()
    else:
        _run()

    return {
        'repairs': repairs,
        'repairs_count': len(repairs),
        'warnings': warnings,
        'clean': (len(repairs) == 0 and len(warnings) == 0),
    }
