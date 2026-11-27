from decimal import Decimal
from django.utils import timezone
from league.models import Gameweek
from treasury.models import WAIVED_FINE_GAMEWEEKS
from treasury.services.reconciliation import compute_league_ledger


def _fmt_num(val: Decimal) -> str:
    val = Decimal(str(val or '0.00')).quantize(Decimal('0.01'))
    if val == val.to_integral_value():
        return f"{int(val):,}"
    return f"{val:,.2f}"


def build_financial_ledger_matrix(max_gws=38):
    """
    Builds an Excel-style 2D matrix of Members (rows) x Gameweeks (columns).
    Delegated to treasury.services.reconciliation.compute_league_ledger() as the
    single canonical source of truth.
    """
    return compute_league_ledger(max_gws=max_gws)


def get_active_gw_flagged_summary(target_gw_num=None, target_gw_number=None) -> dict:
    """
    Computes real-time data for the Active Gameweek Radar on the Financial Ledger
    using the canonical compute_league_ledger() engine:
    1. Flagged Defaulters: Members who owe contributions or unpaid fines for any GW
       whose official kickoff (start_time) has passed.
    2. Pending Contributions: Members not yet 100% cleared for the target GW.
    3. Cleared & Paid: Members whose target GW is 100% cleared (contribution + fine if late).
    """
    now = timezone.now()
    all_gws = list(Gameweek.objects.all().order_by('number'))
    if not all_gws:
        return {}

    target_gw = None
    target_num = target_gw_number if target_gw_number is not None else target_gw_num
    if target_num is not None:
        try:
            target_gw = Gameweek.objects.get(number=int(target_num))
        except (Gameweek.DoesNotExist, ValueError):
            target_gw = None

    if not target_gw:
        target_gw = Gameweek.objects.filter(status__in=['active', 'finalizing']).first()
    if not target_gw:
        target_gw = Gameweek.objects.filter(status='upcoming').order_by('number').first()
    if not target_gw:
        target_gw = Gameweek.objects.filter(status='finished').order_by('-number').first()
    if not target_gw:
        target_gw = all_gws[0]

    # Start / Kickoff status for target GW (when first match starts)
    gw_start = target_gw.start_time
    is_past_start = target_gw.is_past_start or target_gw.status in ['active', 'finalizing', 'finished']
    time_left_seconds = 0
    is_within_24h = False
    time_left_human = ""

    if gw_start and not is_past_start:
        diff = (gw_start - now).total_seconds()
        if diff > 0:
            time_left_seconds = int(diff)
            is_within_24h = (time_left_seconds <= 86400)
            hours = time_left_seconds // 3600
            minutes = (time_left_seconds % 3600) // 60
            days = time_left_seconds // 86400

            if days > 0:
                time_left_human = f"{days}d {hours % 24}h remaining"
            elif hours > 0:
                time_left_human = f"{hours}h {minutes}m remaining"
            else:
                time_left_human = f"{minutes}m remaining"
        else:
            is_past_start = True
            time_left_human = "Gameweek Started"
    else:
        time_left_human = "Gameweek Started" if is_past_start else "TBD"

    # Fine Waiver for current target GW
    is_waived = target_gw.number in WAIVED_FINE_GAMEWEEKS
    waiver_reason = {
        1: "GW 1 Season Kickoff Waiver (No Fines)",
        2: "GW 2 Early Season Setup Waiver (No Fines)",
        19: "GW 19 Mid-Season Holiday Waiver (No Fines)",
        38: "GW 38 Season Finale Waiver (No Fines)",
    }.get(target_gw.number, "")

    if target_gw.status in ['active', 'finalizing']:
        gw_state = 'active'
    elif is_past_start:
        gw_state = 'active' if target_gw.status != 'finished' else 'finished'
    elif is_within_24h:
        gw_state = 'ticking_bomb'
    else:
        gw_state = 'upcoming'

    ledger = compute_league_ledger(max_gws=max(38, len(all_gws)), as_of=now)

    # =========================================================================
    # 1. FLAGGED DEFAULTERS (Across all started GWs)
    # =========================================================================
    flagged_defaulters = []
    total_defaulters_amount = Decimal('0.00')

    for row in ledger['rows']:
        member = row['member']
        member_defaults = []
        member_fee_unpaid = Decimal('0.00')
        member_fines_sum = Decimal('0.00')

        for cell in row['cells']:
            if cell['is_pardoned'] or not cell['gw_started']:
                continue

            is_active_target = (cell['gw_id'] == target_gw.id)
            fee_bal = cell['overdue_contrib']
            fine_unpaid = cell['fine_unpaid_amount']

            if fee_bal > Decimal('0.00'):
                member_fee_unpaid += fee_bal
                member_fines_sum += fine_unpaid
                member_defaults.append({
                    'gw_number': cell['gw_number'],
                    'amount_paid': cell['amount_paid'],
                    'balance_due': fee_bal,
                    'late_fine': fine_unpaid,
                    'is_waived': cell['is_waived'],
                    'is_late_payment': False,
                    'is_fine_paid': (cell['fine_status'] == 'PAID'),
                    'total_due': fee_bal + fine_unpaid,
                })
            elif fine_unpaid > Decimal('0.00'):
                member_fines_sum += fine_unpaid
                member_defaults.append({
                    'gw_number': cell['gw_number'],
                    'amount_paid': cell['amount_paid'],
                    'balance_due': Decimal('0.00'),
                    'late_fine': fine_unpaid,
                    'is_waived': cell['is_waived'],
                    'is_late_payment': True,
                    'is_fine_paid': False,
                    'total_due': fine_unpaid,
                })
            elif cell['is_late'] and is_active_target:
                member_defaults.append({
                    'gw_number': cell['gw_number'],
                    'amount_paid': cell['amount_paid'],
                    'balance_due': Decimal('0.00'),
                    'late_fine': cell['fine_applied'],
                    'is_waived': cell['is_waived'],
                    'is_late_payment': True,
                    'is_fine_paid': True,
                    'total_due': Decimal('0.00'),
                })

        if member_defaults:
            gw_summary_parts = []
            has_late_payment = False
            for d in member_defaults:
                if d.get('is_late_payment'):
                    has_late_payment = True
                    if d.get('is_fine_paid'):
                        gw_summary_parts.append(f"GW {d['gw_number']} (Late Payment - Fine Paid)")
                    else:
                        gw_summary_parts.append(f"GW {d['gw_number']} (Late Payment - Ksh. {_fmt_num(d['total_due'])} Fine Due)")
                elif d['amount_paid'] > Decimal('0.00'):
                    if d['is_waived']:
                        gw_summary_parts.append(f"GW {d['gw_number']} (Bal Ksh. {_fmt_num(d['balance_due'])} (Waived Fine))")
                    elif d['late_fine'] > Decimal('0.00'):
                        gw_summary_parts.append(f"GW {d['gw_number']} (Bal Ksh. {_fmt_num(d['balance_due'])} + {_fmt_num(d['late_fine'])} Fine)")
                    else:
                        gw_summary_parts.append(f"GW {d['gw_number']} (Bal Ksh. {_fmt_num(d['balance_due'])})")
                else:
                    if d['is_waived']:
                        gw_summary_parts.append(f"GW {d['gw_number']} (Ksh. {_fmt_num(d['balance_due'])} (Waived Fine))")
                    elif d['late_fine'] > Decimal('0.00'):
                        gw_summary_parts.append(f"GW {d['gw_number']} (Ksh. {_fmt_num(d['balance_due'])} + {_fmt_num(d['late_fine'])} Fine)")
                    else:
                        gw_summary_parts.append(f"GW {d['gw_number']} (Ksh. {_fmt_num(d['balance_due'])})")

            total_member_due = member_fee_unpaid + member_fines_sum
            total_defaulters_amount += total_member_due

            flagged_defaulters.append({
                'member': member,
                'defaulted_gws': member_defaults,
                'defaulted_count': len(member_defaults),
                'gws_summary_text': " • ".join(gw_summary_parts),
                'total_fee_unpaid': member_fee_unpaid,
                'total_balance_due': member_fee_unpaid,
                'total_fines': member_fines_sum,
                'total_due': total_member_due,
                'has_fines': member_fines_sum > Decimal('0.00'),
                'has_late_payment': has_late_payment,
                'phone_number': member.phone_number,
            })

    flagged_defaulters.sort(key=lambda x: (-x['total_due'], x['member'].manager_name))

    # =========================================================================
    # 2. CURRENT ACTIVE / UPCOMING GAMEWEEK: PENDING & CLEARED
    # =========================================================================
    current_gw_pending = []
    current_gw_cleared = []
    current_gw_pardoned = []
    total_collected_gw = Decimal('0.00')

    for row in ledger['rows']:
        member = row['member']
        cell = next((c for c in row['cells'] if c['gw_id'] == target_gw.id), None)
        if not cell:
            continue

        if cell['is_pardoned']:
            current_gw_pardoned.append({
                'member': member,
                'status': 'PARDON',
                'reason': cell['waiver_or_pardon_reason'] or f"Joined in GW {getattr(member, 'joined_gameweek', 1)}",
            })
            continue

        payment = cell['payment']
        paid = cell['amount_paid']
        total_collected_gw += paid
        base_charge = cell['base_charge']
        fine_unpaid = cell['fine_unpaid_amount']

        if paid >= base_charge and fine_unpaid == Decimal('0.00'):
            mpesa_str = (payment.mpesa_code or '') if payment else ''
            tx_type = (payment.transaction.transaction_type if (payment and payment.transaction) else '')
            is_advance = (
                'Carryover' in mpesa_str
                or 'PRIZE' in mpesa_str
                or tx_type == 'PRIZE_ROLLOVER'
                or bool(cell['timestamp'] and target_gw.deadline_time and cell['timestamp'] < target_gw.deadline_time and len(cell['tx_events']) > 0 and any(e['transaction_type'] == 'PRIZE_ROLLOVER' for e in cell['tx_events']))
            )
            if is_advance and not cell['is_late']:
                # Check if paid purely before target_gw deadline via rollover/carryover
                if 'Carryover' in mpesa_str or 'PRIZE' in mpesa_str or tx_type == 'PRIZE_ROLLOVER':
                    status_lbl = 'Paid (Advance)'
                else:
                    status_lbl = 'Paid (On Time)'
            elif cell['is_late']:
                status_lbl = f"Paid (Late + {_fmt_num(cell['fine_applied'])} Fine)"
            elif cell['fine_status'] == 'WAIVED':
                status_lbl = 'Paid (Fine Waived)'
            else:
                status_lbl = 'Paid (On Time)'

            current_gw_cleared.append({
                'member': member,
                'amount_paid': paid,
                'payment': payment,
                'is_advance': 'Advance' in status_lbl,
                'is_late': cell['is_late'],
                'is_waived': cell['is_waived'],
                'mpesa_code': cell['mpesa_code'],
                'timestamp': cell['timestamp'],
                'status_label': status_lbl,
            })
        elif paid >= base_charge and fine_unpaid > Decimal('0.00'):
            current_gw_pending.append({
                'member': member,
                'amount_paid': paid,
                'balance_due': fine_unpaid,
                'potential_fine': fine_unpaid,
                'total_due': fine_unpaid,
                'is_partial': False,
                'is_fine_only': True,
                'reason': 'Late Payment',
                'phone_number': member.phone_number,
                'payment': payment,
            })
        elif paid > Decimal('0.00'):
            bal = cell['contrib_remaining']
            pot_fine = fine_unpaid
            current_gw_pending.append({
                'member': member,
                'amount_paid': paid,
                'balance_due': bal,
                'potential_fine': pot_fine,
                'total_due': bal + pot_fine,
                'is_partial': True,
                'is_fine_only': False,
                'reason': 'Partial Contribution',
                'phone_number': member.phone_number,
                'payment': payment,
            })
        else:
            bal = base_charge
            pot_fine = fine_unpaid
            current_gw_pending.append({
                'member': member,
                'amount_paid': Decimal('0.00'),
                'balance_due': bal,
                'potential_fine': pot_fine,
                'total_due': bal + pot_fine,
                'is_partial': False,
                'is_fine_only': False,
                'reason': 'Pending Contribution',
                'phone_number': member.phone_number,
                'payment': None,
            })

    total_expected = len(ledger['rows']) - len(current_gw_pardoned)
    cleared_count = len(current_gw_cleared)
    compliance_percent = int((cleared_count / total_expected * 100)) if total_expected > 0 else 100

    return {
        'gw': target_gw,
        'all_gws': all_gws,
        'gw_state': gw_state,
        'is_past_start': is_past_start,
        'is_past_deadline': target_gw.is_past_deadline,
        'is_within_24h': is_within_24h,
        'time_left_seconds': time_left_seconds,
        'time_left_human': time_left_human,
        'is_waived': is_waived,
        'waiver_reason': waiver_reason,
        'flagged_defaulters': flagged_defaulters,
        'defaulters_count': len(flagged_defaulters),
        'total_defaulters_amount': total_defaulters_amount,
        'current_gw_pending': current_gw_pending,
        'pending_count': len(current_gw_pending),
        'current_gw_cleared': current_gw_cleared,
        'cleared_count': cleared_count,
        'current_gw_pardoned': current_gw_pardoned,
        'total_expected': total_expected,
        'compliance_percent': compliance_percent,
        'total_collected_gw': total_collected_gw,
    }
