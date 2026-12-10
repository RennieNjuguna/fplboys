from datetime import timedelta
from decimal import Decimal
import json

from django.core.management import call_command
from django.test import TestCase, Client
from django.urls import reverse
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
)
from treasury.services.payment_allocation import (
    allocate_payment_with_rollover,
    apply_winnings_to_future_gameweeks,
    get_member_available_prize_balance,
)
from treasury.services.ledger_matrix import build_financial_ledger_matrix, get_active_gw_flagged_summary
from treasury.services.pot_calculator import get_treasury_summary, get_member_financial_leaderboard
from treasury.services.reconciliation import (
    compute_league_ledger,
    get_member_ledger_summary,
    get_chronological_ledger_data,
    reconcile_financial_ledger,
)


class ComprehensiveLedgerAndReconciliationTest(TestCase):
    """
    Tests every financial rule from GW1 forward:
    - Exact timestamp comparisons against gw.start_time (immediately before, equal to, immediately after)
    - Same calendar day at different times
    - Partial payments, multiple payments within one GW
    - Unpaid GWs & accumulated outstanding balances
    - Multiple fines across sequential GWs
    - League waivers (GW 1, 2, 19, 38) + manual fine waivers + joined-GW / manual pardons
    - Waivers & pardons NEVER reinstated during repeated reconciliation
    - Idempotent reconciliation (running twice leaves 0 residual repairs)
    - 100% agreement between Matrix, Radar, Pots, Leaderboard, and Manager Payment Statements
    """

    def setUp(self):
        self.client = Client()
        # Base timestamp anchored cleanly so same-day boundary math stays deterministic
        self.base_utc = timezone.now().replace(hour=12, minute=0, second=0, microsecond=0) - timedelta(days=30)

        self.gws = {}
        # GW 1 (waived), GW 2 (waived), GW 3..5 (finished, fines apply), GW 6 (upcoming: past deadline, pre-start), GW 19 (waived upcoming)
        for num in [1, 2, 3, 4, 5, 6, 19]:
            if num <= 5:
                dl = self.base_utc + timedelta(days=num * 7)
                st = 'finished'
            elif num == 6:
                # Deadline passed 30m ago, start_time is deadline + 90m = 60m in the FUTURE!
                dl = timezone.now() - timedelta(minutes=30)
                st = 'upcoming'
            else:
                dl = timezone.now() + timedelta(days=30)
                st = 'upcoming'

            self.gws[num] = Gameweek.objects.create(
                number=num,
                name=f"Gameweek {num}",
                deadline_time=dl,
                status=st,
            )

        self.m1 = Member.objects.create(
            fpl_entry_id=101,
            manager_name="Alice OnTime",
            team_name="Alice XI",
            joined_gameweek=1,
        )
        self.m2 = Member.objects.create(
            fpl_entry_id=102,
            manager_name="Bob LateAndPartial",
            team_name="Bob FC",
            joined_gameweek=1,
        )
        self.m3 = Member.objects.create(
            fpl_entry_id=103,
            manager_name="Charlie JoinedGW2",
            team_name="Charlie Utd",
            joined_gameweek=2,
        )

    def test_timestamp_boundary_before_equal_after_and_same_day(self):
        """
        Verify exact cutoff: tx <= gw.start_time is ON TIME, tx > gw.start_time (even by 1 second on same day) is LATE.
        Also verifies GW6 when deadline_time has passed but start_time has NOT yet started.
        """
        gw3_start = self.gws[3].start_time  # e.g. 13:30 UTC (16:30 EAT) same day as deadline 12:00 UTC

        # 1. Exact same day, 1 second BEFORE kickoff -> ON TIME
        allocate_payment_with_rollover(
            member=self.m1,
            start_gw=self.gws[3],
            total_amount=Decimal('150.00'),
            timestamp=gw3_start - timedelta(seconds=1),
            mpesa_code="BOUND_BEFORE",
        )
        # 2. Exact kickoff instant -> ON TIME (late triggers strictly AFTER kickoff)
        allocate_payment_with_rollover(
            member=self.m3,
            start_gw=self.gws[3],
            total_amount=Decimal('150.00'),
            timestamp=gw3_start,
            mpesa_code="BOUND_EXACT",
        )
        # 3. Same day, 1 second AFTER kickoff -> LATE (triggers Ksh. 50 fine)
        allocate_payment_with_rollover(
            member=self.m2,
            start_gw=self.gws[3],
            total_amount=Decimal('150.00'),
            timestamp=gw3_start + timedelta(seconds=1),
            mpesa_code="BOUND_AFTER",
        )

        tx_before = PaymentTransaction.objects.get(mpesa_code="BOUND_BEFORE")
        tx_exact = PaymentTransaction.objects.get(mpesa_code="BOUND_EXACT")
        tx_after = PaymentTransaction.objects.get(mpesa_code="BOUND_AFTER")

        self.assertFalse(tx_before.is_late)
        self.assertFalse(tx_exact.is_late)
        self.assertTrue(tx_after.is_late)

        p1 = Payment.objects.get(member=self.m1, gameweek=self.gws[3])
        p3 = Payment.objects.get(member=self.m3, gameweek=self.gws[3])
        p2 = Payment.objects.get(member=self.m2, gameweek=self.gws[3])
        self.assertFalse(p1.is_late)
        self.assertFalse(p3.is_late)
        self.assertTrue(p2.is_late)
        self.assertEqual(p2.late_fine_amount, Decimal('50.00'))
        self.assertFalse(p2.fine_paid)

        # Verify GW6 (deadline passed 30m ago, kickoff in +60m): unpaid members must be UPCOMING (0 overdue), not UNPAID
        ledger = compute_league_ledger(max_gws=38)
        row_m1 = next(r for r in ledger['rows'] if r['member'] == self.m1)
        cell_gw6 = next(c for c in row_m1['cells'] if c['gw_number'] == 6)
        self.assertFalse(cell_gw6['gw_started'])
        self.assertEqual(cell_gw6['status'], 'UPCOMING')
        self.assertEqual(cell_gw6['overdue_total'], Decimal('0.00'))

    def test_partial_multiple_payments_and_same_gw_fine_completion(self):
        """
        Scenario:
        - GW3 started: Bob pays 100 BEFORE kickoff, then 100 AFTER kickoff on the same GW3.
        - Expected:
          * Tx1 settles 100 CONTRIBUTION (before kickoff) -> GW3 partial (bal 50 fee).
          * Tx2 (after kickoff) settles remaining 50 CONTRIBUTION -> marks GW3 late -> immediately settles 50 LATE_FINE!
          * Tx1 shows ON TIME (not retroactively blamed for late completion!).
          * Tx2 shows LATE (+50 settled).
          * GW3 ends PAID_LATE_CLEARED, total cash collected = 200 (150 contrib + 50 fine).
        """
        gw3 = self.gws[3]
        allocate_payment_with_rollover(
            member=self.m2,
            start_gw=gw3,
            total_amount=Decimal('100.00'),
            timestamp=gw3.start_time - timedelta(minutes=10),
            mpesa_code="PART1_ONTIME",
        )
        # Check intermediate state after partial before kickoff (GW3 is finished -> started, incomplete -> +50 fine due)
        mid_stmt = get_member_ledger_summary(self.m2)['all_cells']
        c3_mid = next(c for c in mid_stmt if c['gw_number'] == 3)
        self.assertEqual(c3_mid['status'], 'PARTIAL')
        self.assertEqual(c3_mid['amount_paid'], Decimal('100.00'))
        self.assertEqual(c3_mid['contrib_remaining'], Decimal('50.00'))
        self.assertEqual(c3_mid['fine_unpaid_amount'], Decimal('50.00'))

        allocate_payment_with_rollover(
            member=self.m2,
            start_gw=gw3,
            total_amount=Decimal('100.00'),
            timestamp=gw3.start_time + timedelta(minutes=20),
            mpesa_code="PART2_LATE",
        )

        tx1 = PaymentTransaction.objects.get(mpesa_code="PART1_ONTIME")
        tx2 = PaymentTransaction.objects.get(mpesa_code="PART2_LATE")

        # Refresh both transactions
        self.assertFalse(tx1.is_late)
        self.assertEqual(tx1.fines_settled, Decimal('0.00'))
        self.assertTrue(tx2.is_late)
        self.assertEqual(tx2.fines_settled, Decimal('50.00'))

        p = Payment.objects.get(member=self.m2, gameweek=gw3)
        self.assertEqual(p.amount_paid, Decimal('150.00'))
        self.assertTrue(p.is_late)
        self.assertTrue(p.fine_paid)
        self.assertIn("GW 3 (Ksh. 100)", tx1.allocations_summary_text)
        self.assertIn("GW 3", tx2.allocations_summary_text)
        self.assertIn("Fine", tx2.allocations_summary_text)

    def test_waivers_pardons_preserved_and_idempotent_reconciliation(self):
        """
        Verifies:
        1. Joined-GW pardon (Charlie joined GW2 -> GW1 pardoned, 0 charge, 0 fine).
        2. League-wide waiver (GW1, GW2, GW19 late payments never trigger fines; even a stale fine_paid=True on GW19 is cleaned).
        3. Manual fine waiver (`fine_waived=True` and `MemberGameweekExemption`) NEVER reinstated by repeated reconciliation.
        4. Running `reconcile_ledger` twice makes 0 changes on run 2 (idempotent).
        5. Legacy `allocation_type='FINE'` normalized to `'LATE_FINE'`.
        """
        # Alice pays GW1, GW2, GW19 all AFTER their start/deadline (wait GW19 deadline is future so simulate past GW19? Better test GW1, GW2 + manual GW3 waiver)
        allocate_payment_with_rollover(
            member=self.m1,
            start_gw=self.gws[1],
            total_amount=Decimal('150.00'),
            timestamp=self.gws[1].start_time + timedelta(hours=4),
            mpesa_code="GW1_LATE_WAIVED",
        )
        allocate_payment_with_rollover(
            member=self.m1,
            start_gw=self.gws[2],
            total_amount=Decimal('150.00'),
            timestamp=self.gws[2].start_time + timedelta(hours=4),
            mpesa_code="GW2_LATE_WAIVED",
        )
        # Alice also pays GW19 with an artificially corrupted stale fine_paid=True (reproducing prod P#148 bug)
        p19 = Payment.objects.create(
            member=self.m1,
            gameweek=self.gws[19],
            amount_paid=Decimal('150.00'),
            timestamp_received=self.gws[19].deadline_time - timedelta(days=2),
            mpesa_code="GW19_ADVANCE",
            verified=True,
        )
        Payment.objects.filter(pk=p19.pk).update(fine_paid=True)

        # Bob pays GW3 late, then Treasurer grants manual fine waiver on GW3
        allocate_payment_with_rollover(
            member=self.m2,
            start_gw=self.gws[3],
            total_amount=Decimal('150.00'),
            timestamp=self.gws[3].start_time + timedelta(hours=2),
            mpesa_code="BOB_GW3_WAIVED",
        )
        p_bob3 = Payment.objects.get(member=self.m2, gameweek=self.gws[3])
        p_bob3.fine_waived = True
        p_bob3.fine_waived_reason = "M-Pesa downtime exemption"
        p_bob3.late_fine_amount = Decimal('0.00')
        p_bob3.is_late = False
        p_bob3.save()

        # Bob also pays GW4 late with legacy allocation_type='FINE' and MemberGameweekExemption on GW5
        tx_bob4 = PaymentTransaction.objects.create(
            member=self.m2,
            starting_gameweek=self.gws[4],
            amount=Decimal('200.00'),
            timestamp_received=self.gws[4].start_time + timedelta(hours=3),
            mpesa_code="BOB_GW4_LEGACY_FINE",
            verified=True,
        )
        p_bob4 = Payment.objects.create(
            member=self.m2,
            gameweek=self.gws[4],
            transaction=tx_bob4,
            amount_paid=Decimal('150.00'),
            timestamp_received=tx_bob4.timestamp_received,
            is_late=False,  # Intentionally stale before reconcile!
            late_fine_amount=Decimal('0.00'),
            fine_paid=False,
            mpesa_code="BOB_GW4_LEGACY_FINE",
            verified=True,
        )
        TransactionAllocation.objects.create(transaction=tx_bob4, payment=p_bob4, amount=Decimal('150.00'), allocation_type='CONTRIBUTION')
        TransactionAllocation.objects.create(transaction=tx_bob4, payment=p_bob4, amount=Decimal('50.00'), allocation_type='FINE')

        # Active manual exemption on Bob GW5 (unpaid on GW5, but fine must stay waived = 0 fine)
        MemberGameweekExemption.objects.create(
            member=self.m2,
            gameweek=self.gws[5],
            exemption_type='FINE_WAIVER',
            reason="Hospitalized exemption",
        )

        # First reconciliation run
        res1 = reconcile_financial_ledger(apply_changes=True)
        self.assertGreater(res1['repairs_count'], 0)
        self.assertEqual(res1['warnings'], [])

        # Confirm legacy 'FINE' normalized, P#148 stale fine_paid cleared, Bob GW4 synced, Bob GW3 manual waiver NOT reinstated
        self.assertEqual(TransactionAllocation.objects.filter(allocation_type='FINE').count(), 0)
        p19.refresh_from_db()
        self.assertFalse(p19.fine_paid)
        self.assertTrue(p19.fine_waived)

        p_bob3.refresh_from_db()
        self.assertTrue(p_bob3.fine_waived)
        self.assertEqual(p_bob3.late_fine_amount, Decimal('0.00'))

        p_bob4.refresh_from_db()
        self.assertTrue(p_bob4.is_late)
        self.assertEqual(p_bob4.late_fine_amount, Decimal('50.00'))
        self.assertTrue(p_bob4.fine_paid)

        # Second reconciliation run MUST be a complete no-op (idempotent)
        res2 = reconcile_financial_ledger(apply_changes=True)
        self.assertEqual(res2['repairs_count'], 0)
        self.assertTrue(res2['clean'])

        # Check Charlie GW1 pardon + Bob GW5 waived unpaid fine
        ledger = compute_league_ledger(max_gws=38)
        row_c = next(r for r in ledger['rows'] if r['member'] == self.m3)
        cell_c1 = next(c for c in row_c['cells'] if c['gw_number'] == 1)
        self.assertEqual(cell_c1['status'], 'PARDON')
        self.assertEqual(cell_c1['overdue_total'], Decimal('0.00'))

        row_b = next(r for r in ledger['rows'] if r['member'] == self.m2)
        cell_b5 = next(c for c in row_b['cells'] if c['gw_number'] == 5)
        self.assertEqual(cell_b5['fine_status'], 'WAIVED')
        self.assertEqual(cell_b5['fine_applied'], Decimal('0.00'))
        self.assertEqual(cell_b5['overdue_total'], Decimal('150.00'))  # No +50 fine reinstated!

    def test_cross_module_parity_and_views(self):
        """
        Ensures Financial Ledger Matrix, Active Radar, Treasury Pots, Leaderboard, Chronological Audit,
        Member properties, and every Manager Statement return identical figures and render cleanly.
        """
        # Create diverse activity: Alice pays GW1..6 (advance on GW6), Bob pays GW1..2 only (defaulted GW3,4,5 -> 3*(150+50)=600 overdue)
        allocate_payment_with_rollover(
            member=self.m1,
            start_gw=self.gws[1],
            total_amount=Decimal('900.00'),
            timestamp=self.gws[1].start_time - timedelta(days=1),
            mpesa_code="ALICE_BULK_6",
        )
        allocate_payment_with_rollover(
            member=self.m2,
            start_gw=self.gws[1],
            total_amount=Decimal('300.00'),
            timestamp=self.gws[1].start_time - timedelta(hours=2),
            mpesa_code="BOB_GW1_2",
        )
        # Bob also clears GW3 fee ONLY late after GW3 kickoff (unpaid fine = 50 on GW3!)
        allocate_payment_with_rollover(
            member=self.m2,
            start_gw=self.gws[3],
            total_amount=Decimal('150.00'),
            timestamp=self.gws[3].start_time + timedelta(hours=1),
            mpesa_code="BOB_GW3_LATE_NOFINE",
        )
        GameweekResult.objects.create(member=self.m1, gameweek=self.gws[1], gw_points=70, net_points=70, gw_prize_won=Decimal('500.00'), is_top3=True, league_rank=1)

        matrix = build_financial_ledger_matrix(max_gws=38)
        treasury = get_treasury_summary()
        radar = get_active_gw_flagged_summary()
        leaderboard = get_member_financial_leaderboard()
        chronological = get_chronological_ledger_data(max_gws=38)

        # Total Revenue Collected: 900 + 300 + 150 = 1350 contrib, 0 fines paid
        self.assertEqual(treasury['total_contrib_collected'], Decimal('1350.00'))
        self.assertEqual(treasury['bbq_fines_portion'], Decimal('0.00'))
        self.assertEqual(treasury['total_revenue_collected'], Decimal('1350.00'))
        self.assertEqual(matrix['grand_total_collected'], treasury['total_contrib_collected'])

        # Overdue Check:
        # Bob owes: GW3 (0 + 50 fine) + GW4 (150 + 50 fine) + GW5 (150 + 50 fine) = 450
        # Charlie owes: GW2 (150 + 0 waived) + GW3 (150 + 50) + GW4 (150 + 50) + GW5 (150 + 50) = 750
        # Alice owes: 0 (Advance Credit = 150 on GW6)
        self.assertEqual(treasury['outstanding_dues'], Decimal('1200.00'))
        self.assertEqual(matrix['grand_total_overdue'], Decimal('1200.00'))
        self.assertEqual(radar['total_defaulters_amount'], Decimal('1200.00'))
        self.assertEqual(treasury['advance_credit'], Decimal('150.00'))

        # Parity with every Member property, Leaderboard entry, and Manager Statement
        for row in matrix['rows']:
            m = row['member']
            stmt = get_member_ledger_summary(m, max_gws=38)['summary']
            lb = next(item for item in leaderboard if item['member'] == m)

            self.assertEqual(m.total_paid_contributions, row['total_paid'])
            self.assertEqual(m.total_fines_incurred, row['total_fines'])
            self.assertEqual(m.total_outstanding_due, row['overdue_due'])
            self.assertEqual(m.net_profit_loss, row['net_pl'])

            self.assertEqual(stmt['total_paid'], row['total_paid'])
            self.assertEqual(stmt['overdue_due'], row['overdue_due'])
            self.assertEqual(stmt['advance_credit'], row['advance_credit'])
            self.assertEqual(stmt['total_fines'], row['total_fines'])
            self.assertEqual(stmt['net_pl'], row['net_pl'])

            self.assertEqual(lb['total_paid'], row['total_paid'])
            self.assertEqual(lb['overdue_due'], row['overdue_due'])
            self.assertEqual(lb['net_pl'], row['net_pl'])

        # Views HTTP 200 smoke test across all tabs & manager statements
        self.assertEqual(self.client.get(reverse('financial_ledger')).status_code, 200)
        self.assertEqual(self.client.get(reverse('financial_ledger') + '?tab=chronological').status_code, 200)
        self.assertEqual(self.client.get(reverse('financial_ledger') + f'?tab=chronological&member={self.m2.id}').status_code, 200)
        self.assertEqual(self.client.get(reverse('financial_ledger') + '?tab=earnings').status_code, 200)
        for m in [self.m1, self.m2, self.m3]:
            resp = self.client.get(reverse('manager_detail', args=[m.id]))
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, m.manager_name)

        # Management command test
        call_command('reconcile_ledger', '--dry-run')
        self.assertEqual(len(chronological['tx_timeline']), 3)

    def test_prize_rollover_after_kickoff_incurs_no_fine_and_keeps_prize_eligibility(self):
        """
        Prize rollover (PRIZE_ROLLOVER) contributions applied after GW kickoff never incur
        late fines or disqualify the member from GW prizes, while late M-Pesa cash still does.
        """
        from league.services.payout_engine import is_member_eligible_for_prize

        # Alice pays GW1..3 on time and wins 75 in GW2 + 250 in GW3
        allocate_payment_with_rollover(
            member=self.m1,
            start_gw=self.gws[1],
            total_amount=Decimal('450.00'),
            timestamp=self.gws[1].start_time - timedelta(days=1),
            mpesa_code="ALICE_1_3",
        )
        GameweekResult.objects.create(
            member=self.m1, gameweek=self.gws[2], gw_points=70, net_points=70,
            gw_prize_won=Decimal('75.00'), is_top3=True, league_rank=3,
        )
        GameweekResult.objects.create(
            member=self.m1, gameweek=self.gws[3], gw_points=85, net_points=85,
            gw_prize_won=Decimal('250.00'), is_top3=True, league_rank=1,
        )

        # Before GW4 kickoff: 75 prize rolls into GW4
        apply_winnings_to_future_gameweeks(
            self.m1, Decimal('75.00'), start_gw_number=4,
            timestamp=self.gws[4].start_time - timedelta(hours=2),
        )
        # 17 minutes AFTER GW4 kickoff: remaining 250 prize rolls over (like Renny's GW14 -> GW15 -> GW16)
        apply_winnings_to_future_gameweeks(
            self.m1, Decimal('250.00'),
            timestamp=self.gws[4].start_time + timedelta(minutes=17),
        )

        p4 = Payment.objects.get(member=self.m1, gameweek=self.gws[4])
        p5 = Payment.objects.get(member=self.m1, gameweek=self.gws[5])
        p6 = Payment.objects.get(member=self.m1, gameweek=self.gws[6])
        self.assertEqual(p4.amount_paid, Decimal('150.00'))
        self.assertFalse(p4.is_late)
        self.assertEqual(p4.late_fine_amount, Decimal('0.00'))
        self.assertFalse(p4.fine_paid)
        self.assertEqual(p5.amount_paid, Decimal('150.00'))
        self.assertFalse(p5.is_late)
        self.assertEqual(p6.amount_paid, Decimal('25.00'))
        self.assertFalse(p6.is_late)
        self.assertTrue(is_member_eligible_for_prize(self.m1, self.gws[4]))

        late_rollover_tx = PaymentTransaction.objects.filter(
            member=self.m1, transaction_type='PRIZE_ROLLOVER', amount=Decimal('250.00')
        ).first()
        self.assertFalse(late_rollover_tx.is_late)
        self.assertEqual(late_rollover_tx.fines_settled, Decimal('0.00'))
        self.assertEqual(late_rollover_tx.fines_triggered, Decimal('0.00'))
        self.assertEqual(
            late_rollover_tx.allocations_summary_text,
            "GW 4 (Ksh. 75) • GW 5 (Ksh. 150) • GW 6 (Ksh. 25)"
        )

        # Mixed case 1: Charlie pays 75 cash ON TIME before GW3 kickoff, then 75 PRIZE_ROLLOVER AFTER kickoff -> NO fine
        allocate_payment_with_rollover(
            member=self.m3, start_gw=self.gws[3], total_amount=Decimal('75.00'),
            timestamp=self.gws[3].start_time - timedelta(hours=1), mpesa_code="CHARLIE_ONTIME_75",
        )
        GameweekResult.objects.create(
            member=self.m3, gameweek=self.gws[2], gw_points=80, net_points=80,
            gw_prize_won=Decimal('75.00'), is_top3=True, league_rank=2,
        )
        apply_winnings_to_future_gameweeks(
            self.m3, Decimal('75.00'), start_gw_number=3,
            timestamp=self.gws[3].start_time + timedelta(hours=1),
        )
        p_c3 = Payment.objects.get(member=self.m3, gameweek=self.gws[3])
        self.assertEqual(p_c3.amount_paid, Decimal('150.00'))
        self.assertFalse(p_c3.is_late)
        self.assertEqual(p_c3.late_fine_amount, Decimal('0.00'))

        # Mixed case 2: Bob receives 100 PRIZE_ROLLOVER before GW3 kickoff, then pays 50 M-PESA AFTER kickoff -> LATE (+50 fine)
        GameweekResult.objects.create(
            member=self.m2, gameweek=self.gws[2], gw_points=75, net_points=75,
            gw_prize_won=Decimal('100.00'), is_top3=True, league_rank=3,
        )
        apply_winnings_to_future_gameweeks(
            self.m2, Decimal('100.00'), start_gw_number=3,
            timestamp=self.gws[3].start_time - timedelta(days=1),
        )
        allocate_payment_with_rollover(
            member=self.m2, start_gw=self.gws[3], total_amount=Decimal('50.00'),
            timestamp=self.gws[3].start_time + timedelta(minutes=30), mpesa_code="BOB_LATE_CASH_50",
        )
        p_b3 = Payment.objects.get(member=self.m2, gameweek=self.gws[3])
        self.assertEqual(p_b3.amount_paid, Decimal('150.00'))
        self.assertTrue(p_b3.is_late)
        self.assertEqual(p_b3.late_fine_amount, Decimal('50.00'))

        # Brand-new full 150 PRIZE_ROLLOVER after GW4 kickoff -> NO fine
        GameweekResult.objects.create(
            member=self.m3, gameweek=self.gws[3], gw_points=90, net_points=90,
            gw_prize_won=Decimal('150.00'), is_top3=True, league_rank=1,
        )
        apply_winnings_to_future_gameweeks(
            self.m3, Decimal('150.00'), start_gw_number=4,
            timestamp=self.gws[4].start_time + timedelta(hours=3),
        )
        p_c4 = Payment.objects.get(member=self.m3, gameweek=self.gws[4])
        self.assertEqual(p_c4.amount_paid, Decimal('150.00'))
        self.assertFalse(p_c4.is_late)

        # Ledger parity check for Alice (0 fines across all GWs, 25.00 advance on upcoming GW6)
        stmt_alice = get_member_ledger_summary(self.m1, max_gws=38)['summary']
        self.assertEqual(stmt_alice['total_fines'], Decimal('0.00'))
        self.assertEqual(stmt_alice['total_fines_paid'], Decimal('0.00'))
        self.assertEqual(stmt_alice['total_paid'], Decimal('775.00'))
        self.assertEqual(stmt_alice['advance_credit'], Decimal('25.00'))
        self.assertEqual(stmt_alice['overdue_due'], Decimal('0.00'))

    def test_reconciliation_repairs_historical_prize_rollover_fine_and_reallocates(self):
        """
        Simulates a corrupted historical prize rollover (like Renny's GW14) where Ksh. 50
        was erroneously charged as a LATE_FINE and deducted from the prize rollover.
        Verifies dry-run detection, full reversal & forward reallocation (GW4 -> 150, GW5 -> 25),
        PrizePayout consistency, and idempotency on second run.
        """
        allocate_payment_with_rollover(
            member=self.m1, start_gw=self.gws[1], total_amount=Decimal('300.00'),
            timestamp=self.gws[1].start_time - timedelta(days=1), mpesa_code="ALICE_1_2",
        )
        GameweekResult.objects.create(
            member=self.m1, gameweek=self.gws[1], gw_points=70, net_points=70,
            gw_prize_won=Decimal('75.00'), is_top3=True, league_rank=3,
        )
        GameweekResult.objects.create(
            member=self.m1, gameweek=self.gws[2], gw_points=85, net_points=85,
            gw_prize_won=Decimal('250.00'), is_top3=True, league_rank=1,
        )

        # Prior 75 prize rollover before GW3 kickoff
        apply_winnings_to_future_gameweeks(
            self.m1, Decimal('75.00'), start_gw_number=3,
            timestamp=self.gws[3].start_time - timedelta(hours=4),
        )
        p3 = Payment.objects.get(member=self.m1, gameweek=self.gws[3])

        # Simulate legacy/corrupted post-kickoff 250 PRIZE_ROLLOVER: 75 GW3 contrib + 50 GW3 fine + 125 GW4 contrib
        late_ts = self.gws[3].start_time + timedelta(minutes=17)
        tx_bad = PaymentTransaction.objects.create(
            member=self.m1,
            starting_gameweek=self.gws[3],
            amount=Decimal('250.00'),
            mpesa_code='PRIZE-WINNINGS',
            transaction_type='PRIZE_ROLLOVER',
            timestamp_received=late_ts,
            verified=True,
        )
        TransactionAllocation.objects.create(transaction=tx_bad, payment=p3, amount=Decimal('75.00'), allocation_type='CONTRIBUTION')
        TransactionAllocation.objects.create(transaction=tx_bad, payment=p3, amount=Decimal('50.00'), allocation_type='LATE_FINE')
        Payment.objects.filter(pk=p3.pk).update(
            amount_paid=Decimal('150.00'),
            timestamp_received=late_ts,
            is_late=True,
            late_fine_amount=Decimal('50.00'),
            fine_paid=True,
        )
        p4 = Payment.objects.create(
            transaction=tx_bad,
            member=self.m1,
            gameweek=self.gws[4],
            amount_paid=Decimal('125.00'),
            timestamp_received=late_ts,
            mpesa_code='PRIZE-WINNINGS',
            verified=True,
        )
        TransactionAllocation.objects.create(transaction=tx_bad, payment=p4, amount=Decimal('125.00'), allocation_type='CONTRIBUTION')
        PrizePayout.objects.create(
            member=self.m1, gameweek=self.gws[3], transaction=tx_bad, amount=Decimal('75.00'),
            payout_method='REINVESTED', notes='Reinvested prize into GW 3 contribution', disbursed_at=late_ts,
        )
        PrizePayout.objects.create(
            member=self.m1, gameweek=self.gws[3], transaction=tx_bad, amount=Decimal('50.00'),
            payout_method='REINVESTED', notes='Reinvested prize into GW 3 late fine', disbursed_at=late_ts,
        )
        PrizePayout.objects.create(
            member=self.m1, gameweek=self.gws[4], transaction=tx_bad, amount=Decimal('125.00'),
            payout_method='REINVESTED', notes='Reinvested prize into GW 4 contribution', disbursed_at=late_ts,
        )

        # Dry run detects repairs without mutating DB
        dry = reconcile_financial_ledger(apply_changes=False, member=self.m1)
        self.assertGreater(dry['repairs_count'], 0)
        p3.refresh_from_db()
        self.assertTrue(p3.is_late)
        self.assertEqual(TransactionAllocation.objects.filter(transaction=tx_bad, allocation_type='LATE_FINE').count(), 1)

        # Apply repair
        res = reconcile_financial_ledger(apply_changes=True, member=self.m1)
        self.assertGreater(res['repairs_count'], 0)
        self.assertEqual(res['warnings'], [])

        p3.refresh_from_db()
        p4.refresh_from_db()
        p5 = Payment.objects.get(member=self.m1, gameweek=self.gws[5])

        self.assertEqual(p3.amount_paid, Decimal('150.00'))
        self.assertFalse(p3.is_late)
        self.assertEqual(p3.late_fine_amount, Decimal('0.00'))
        self.assertFalse(p3.fine_paid)
        self.assertEqual(p4.amount_paid, Decimal('150.00'))
        self.assertEqual(p5.amount_paid, Decimal('25.00'))
        self.assertEqual(p5.mpesa_code, 'PRIZE-WINNINGS')
        self.assertFalse(p5.is_late)

        self.assertEqual(TransactionAllocation.objects.filter(transaction=tx_bad, allocation_type='LATE_FINE').count(), 0)
        self.assertEqual(
            list(tx_bad.allocation_records.order_by('payment__gameweek__number').values_list('payment__gameweek__number', 'allocation_type', 'amount')),
            [
                (3, 'CONTRIBUTION', Decimal('75.00')),
                (4, 'CONTRIBUTION', Decimal('150.00')),
                (5, 'CONTRIBUTION', Decimal('25.00')),
            ]
        )
        self.assertEqual(
            tx_bad.allocations_summary_text,
            "GW 3 (Ksh. 75) • GW 4 (Ksh. 150) • GW 5 (Ksh. 25)"
        )
        self.assertFalse(tx_bad.is_late)
        self.assertEqual(get_member_available_prize_balance(self.m1), Decimal('0.00'))
        reinvested_total = sum(
            (pp.amount for pp in PrizePayout.objects.filter(transaction=tx_bad, payout_method='REINVESTED')),
            Decimal('0.00'),
        )
        self.assertEqual(reinvested_total, Decimal('250.00'))

        # Second run is 100% idempotent
        res2 = reconcile_financial_ledger(apply_changes=True, member=self.m1)
        self.assertEqual(res2['repairs_count'], 0)
        self.assertTrue(res2['clean'])
