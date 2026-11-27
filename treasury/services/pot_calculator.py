from decimal import Decimal
from django.db.models import Sum, Count, Q
from league.models import Member, Gameweek, GameweekResult
from treasury.models import Payment
from treasury.services.reconciliation import compute_league_ledger


def get_treasury_summary():
    """
    Computes overall pot balances and league financial health metrics
    using the canonical compute_league_ledger() engine.
    - Contributions split 1/3 BBQ, 1/3 Jackpot, 1/3 Weekly Prize Pool.
    - Only PAID fines route into the BBQ Pot (100%). Unpaid fines are tracked
      separately in outstanding_fines / outstanding_dues.
    - Advance payments are tracked separately in advance_credit and NEVER
      offset another manager's overdue debt.
    """
    ledger = compute_league_ledger(max_gws=38)

    total_contrib_collected = ledger['grand_total_collected']
    total_fines_collected = ledger['grand_total_fines_paid']
    total_fines_incurred = ledger['grand_total_fines']
    total_fines_unpaid = ledger['grand_total_fines_unpaid']
    total_fines_waived = ledger['grand_total_fines_waived']
    total_revenue_collected = total_contrib_collected + total_fines_collected

    verified_payments = Payment.objects.filter(verified=True)
    total_verified_count = verified_payments.count()

    # Pot breakdowns (to the exact cent across all verified payments)
    standard_bbq_portion = Decimal('0.00')
    standard_jackpot_portion = Decimal('0.00')
    standard_prize_pool_portion = Decimal('0.00')

    for row in ledger['rows']:
        for cell in row['cells']:
            base_amt = cell['amount_paid']
            if base_amt <= Decimal('0.00'):
                continue
            bbq_part = (base_amt / Decimal('3')).quantize(Decimal('0.01'), rounding='ROUND_HALF_UP')
            jack_part = (base_amt / Decimal('3')).quantize(Decimal('0.01'), rounding='ROUND_HALF_UP')
            prize_part = base_amt - bbq_part - jack_part

            standard_bbq_portion += bbq_part
            standard_jackpot_portion += jack_part
            standard_prize_pool_portion += prize_part

    # Paid late fines route 100% into the BBQ Pot
    total_bbq_pot = standard_bbq_portion + total_fines_collected
    total_jackpot_pot = standard_jackpot_portion

    # Prizes distributed
    total_prizes_distributed = GameweekResult.objects.aggregate(
        Sum('gw_prize_won')
    )['gw_prize_won__sum'] or Decimal('0.00')
    total_prizes_distributed = Decimal(str(total_prizes_distributed))

    # Weekly prize pool net balance
    prize_pool_balance = standard_prize_pool_portion - total_prizes_distributed

    # Started gameweeks (kickoff passed or active/finalizing/finished)
    started_cols = [c for c in ledger['column_summaries'] if c['gw_started']]
    gws_count = len(started_cols)
    expected_contrib_to_date = sum(
        (Decimal(str(c['expected_count'])) * Decimal('150.00') for c in started_cols),
        Decimal('0.00')
    )
    expected_fines_to_date = total_fines_incurred
    expected_total_to_date = expected_contrib_to_date

    # Arrears & advance credits kept strictly separated by member
    outstanding_contrib_dues = sum(
        (r['overdue_contrib'] for r in ledger['rows']),
        Decimal('0.00')
    )
    outstanding_dues = ledger['grand_total_overdue']
    advance_credit = ledger['grand_total_advance']
    late_payments_count = sum(r['late_count'] for r in ledger['rows'])

    return {
        'total_revenue_collected': total_revenue_collected,
        'total_contrib_collected': total_contrib_collected,
        'total_bbq_pot': total_bbq_pot,
        'bbq_standard_portion': standard_bbq_portion,
        'bbq_fines_portion': total_fines_collected,
        'total_jackpot_pot': total_jackpot_pot,
        'total_prize_pool_collected': standard_prize_pool_portion,
        'total_prizes_distributed': total_prizes_distributed,
        'prize_pool_balance': prize_pool_balance,
        'gws_count': gws_count,
        'expected_contrib_to_date': expected_contrib_to_date,
        'expected_fines_to_date': expected_fines_to_date,
        'expected_total_to_date': expected_total_to_date,
        'outstanding_contrib_dues': outstanding_contrib_dues,
        'outstanding_fines': total_fines_unpaid,
        'outstanding_dues': outstanding_dues,
        'total_fines_incurred': total_fines_incurred,
        'total_fines_waived': total_fines_waived,
        'advance_credit': advance_credit,
        'verified_payments_count': total_verified_count,
        'late_payments_count': late_payments_count,
    }


def get_member_financial_leaderboard():
    """
    Returns a sorted list of members ranked by Net Profit / Loss using the
    canonical compute_league_ledger() engine:
    Net P/L = Total Prizes Won - (Total Standard Contributions Paid + Total Fines Incurred)
    """
    ledger = compute_league_ledger(max_gws=38)

    top3_counts = {
        item['member_id']: item['cnt']
        for item in GameweekResult.objects.filter(is_top3=True)
        .values('member_id')
        .annotate(cnt=Count('id'))
    }

    leaderboard = []
    for row in ledger['rows']:
        m = row['member']
        paid_count = sum(1 for c in row['cells'] if c['payment'] is not None)
        top3_count = top3_counts.get(m.id, 0)
        total_points = m.total_overall_points

        leaderboard.append({
            'member': m,
            'total_paid': row['total_paid'],
            'total_fines': row['total_fines'],
            'total_fines_paid': row['total_fines_paid'],
            'total_fines_unpaid': row['total_fines_unpaid'],
            'total_fines_waived': row['total_fines_waived'],
            'total_outflow': row['total_outflow'],
            'overdue_due': row['overdue_due'],
            'advance_credit': row['advance_credit'],
            'total_won': row['total_prizes'],
            'net_pl': row['net_pl'],
            'late_count': row['late_count'],
            'unpaid_count': row['unpaid_count'],
            'paid_count': paid_count,
            'top3_count': top3_count,
            'total_points': total_points,
        })

    # Sort primarily by Net P/L descending, then by total points
    leaderboard.sort(key=lambda x: (x['net_pl'], x['total_points']), reverse=True)

    for idx, item in enumerate(leaderboard, start=1):
        item['rank'] = idx

    return leaderboard
