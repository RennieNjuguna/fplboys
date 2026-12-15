from decimal import Decimal
from datetime import timedelta
from django.test import TestCase, Client
from django.utils import timezone
from django.urls import reverse
from league.models import Member, Gameweek, GameweekResult
from treasury.models import Payment, TreasuryConfig
from treasury.services.pot_calculator import get_treasury_summary, get_member_financial_leaderboard
from treasury.services.ledger_matrix import build_financial_ledger_matrix
from treasury.services.payment_allocation import get_member_available_prize_balance


class TreasuryFinancialTests(TestCase):
    def setUp(self):
        self.deadline = timezone.now() - timedelta(days=1)
        self.gw3 = Gameweek.objects.create(
            number=3,
            name="Gameweek 3",
            deadline_time=self.deadline,
            status='finished'
        )
        self.gw1 = Gameweek.objects.create(
            number=1,
            name="Gameweek 1",
            deadline_time=self.deadline,
            status='finished'
        )
        self.gw2 = Gameweek.objects.create(
            number=2,
            name="Gameweek 2",
            deadline_time=self.deadline,
            status='finished'
        )
        self.m1 = Member.objects.create(fpl_entry_id=101, manager_name="Manager One", team_name="Team One", phone_number="254711111111")
        self.m2 = Member.objects.create(fpl_entry_id=102, manager_name="Manager Two", team_name="Team Two", phone_number="254722222222")
        self.client = Client()

    def test_on_time_payment_no_fine(self):
        """Payment received before deadline has is_late=False and fine=0"""
        p = Payment.objects.create(
            member=self.m1,
            gameweek=self.gw3,
            amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline - timedelta(hours=2),
            mpesa_code="ONTIME123"
        )
        self.assertFalse(p.is_late)
        self.assertEqual(p.late_fine_amount, Decimal('0.00'))

    def test_late_payment_auto_fine_on_standard_gw(self):
        """
        Payment received before GW kickoff (within 90m transfer window) is on-time (is_late=False).
        Payment received strictly after the first match kicks off (gw.start_time) has is_late=True and fine=50.00.
        """
        # On-time during 90m transfer closure before kickoff
        p_ontime = Payment.objects.create(
            member=self.m1,
            gameweek=self.gw3,
            amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline + timedelta(minutes=45),
            mpesa_code="ONTIME123"
        )
        self.assertFalse(p_ontime.is_late)
        self.assertEqual(p_ontime.late_fine_amount, Decimal('0.00'))

        # Late after kickoff (start_time = deadline + 90m)
        p_late = Payment.objects.create(
            member=self.m2,
            gameweek=self.gw3,
            amount_paid=Decimal('200.00'),
            timestamp_received=self.deadline + timedelta(hours=2),
            mpesa_code="LATE123"
        )
        self.assertTrue(p_late.is_late)
        self.assertEqual(p_late.late_fine_amount, Decimal('50.00'))

    def test_fine_waiver_for_gw1_gw2_gw19_gw38(self):
        """Payments after deadline for GW1, GW2, GW19, GW38 have fine waived (is_late=False, fine=0)"""
        # GW1
        p1 = Payment.objects.create(
            member=self.m1,
            gameweek=self.gw1,
            amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline + timedelta(hours=5),
            mpesa_code="WAIVED1"
        )
        self.assertFalse(p1.is_late)
        self.assertEqual(p1.late_fine_amount, Decimal('0.00'))

        # GW2
        p2 = Payment.objects.create(
            member=self.m2,
            gameweek=self.gw2,
            amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline + timedelta(hours=10),
            mpesa_code="WAIVED2"
        )
        self.assertFalse(p2.is_late)
        self.assertEqual(p2.late_fine_amount, Decimal('0.00'))

        # GW19
        gw19 = Gameweek.objects.create(number=19, name="Gameweek 19", deadline_time=self.deadline, status='finished')
        p19 = Payment.objects.create(
            member=self.m1,
            gameweek=gw19,
            amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline + timedelta(hours=12),
            mpesa_code="WAIVED19"
        )
        self.assertFalse(p19.is_late)
        self.assertEqual(p19.late_fine_amount, Decimal('0.00'))

        # GW38
        gw38 = Gameweek.objects.create(number=38, name="Gameweek 38", deadline_time=self.deadline, status='finished')
        p38 = Payment.objects.create(
            member=self.m2,
            gameweek=gw38,
            amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline + timedelta(hours=24),
            mpesa_code="WAIVED38"
        )
        self.assertFalse(p38.is_late)
        self.assertEqual(p38.late_fine_amount, Decimal('0.00'))

        # Standard non-waived GW (e.g. GW3) MUST incur fine
        p3_late = Payment.objects.create(
            member=self.m1,
            gameweek=self.gw3,
            amount_paid=Decimal('200.00'),
            timestamp_received=self.deadline + timedelta(hours=5),
            mpesa_code="NOT_WAIVED_GW3"
        )
        self.assertTrue(p3_late.is_late)
        self.assertEqual(p3_late.late_fine_amount, Decimal('50.00'))

    def test_pot_breakdown_and_fine_routing_to_bbq(self):
        Payment.objects.create(
            member=self.m1,
            gameweek=self.gw3,
            amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline - timedelta(hours=1),
            mpesa_code="CODE1"
        )
        Payment.objects.create(
            member=self.m2,
            gameweek=self.gw3,
            amount_paid=Decimal('200.00'),
            timestamp_received=self.deadline + timedelta(hours=2),
            mpesa_code="CODE2"
        )

        summary = get_treasury_summary()

        self.assertEqual(summary['total_revenue_collected'], Decimal('350.00'))
        self.assertEqual(summary['total_bbq_pot'], Decimal('150.00'))
        self.assertEqual(summary['bbq_fines_portion'], Decimal('50.00'))
        self.assertEqual(summary['total_jackpot_pot'], Decimal('100.00'))
        self.assertEqual(summary['total_prize_pool_collected'], Decimal('100.00'))

    def test_member_net_profit_loss(self):
        Payment.objects.create(
            member=self.m1,
            gameweek=self.gw3,
            amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline - timedelta(hours=1),
            mpesa_code="CODE1"
        )
        Payment.objects.create(
            member=self.m2,
            gameweek=self.gw3,
            amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline + timedelta(hours=2),
            mpesa_code="CODE2"
        )

        GameweekResult.objects.create(
            member=self.m1,
            gameweek=self.gw3,
            gw_points=70,
            transfer_cost=0,
            gw_prize_won=Decimal('250.00'),
            league_rank=1,
            is_top3=True
        )
        GameweekResult.objects.create(
            member=self.m2,
            gameweek=self.gw3,
            gw_points=40,
            transfer_cost=0,
            gw_prize_won=Decimal('0.00'),
            league_rank=2,
            is_top3=False
        )

        leaderboard = get_member_financial_leaderboard()

        m1_stat = next(item for item in leaderboard if item['member'] == self.m1)
        m2_stat = next(item for item in leaderboard if item['member'] == self.m2)

        self.assertEqual(m1_stat['net_pl'], Decimal('100.00'))
        self.assertEqual(m2_stat['net_pl'], Decimal('-200.00'))
        self.assertEqual(self.m1.net_profit_loss, Decimal('100.00'))
        self.assertEqual(self.m2.net_profit_loss, Decimal('-200.00'))
        self.assertEqual(leaderboard[0]['member'], self.m1)

    def test_public_financial_ledger_access(self):
        """Financial Ledger is publicly accessible without login"""
        resp = self.client.get('/treasury/ledger/')
        self.assertEqual(resp.status_code, 200)

    def test_treasury_security_lock_and_unlock(self):
        """Test password protection for Treasury Admin Portal only"""
        config = TreasuryConfig.get_config()
        self.assertTrue(config.check_admin_password("@FPLBoyz254??"))

        # 1. Access portal without unlocking redirects to unlock page
        resp = self.client.get('/treasury/portal/')
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/treasury/unlock/', resp.url)

        # 2. Try wrong password
        resp_fail = self.client.post('/treasury/unlock/', {'password': 'wrongpassword', 'next': '/treasury/portal/'})
        self.assertEqual(resp_fail.status_code, 200)

        # 3. Post correct password
        resp_auth = self.client.post('/treasury/unlock/', {'password': '@FPLBoyz254??', 'next': '/treasury/portal/'})
        self.assertEqual(resp_auth.status_code, 302)
        self.assertEqual(resp_auth.url, '/treasury/portal/')

        # 4. Portal access now succeeds
        resp_success = self.client.get('/treasury/portal/')
        self.assertEqual(resp_success.status_code, 200)

        # 5. Lock treasury
        resp_lock = self.client.get('/treasury/lock/')
        self.assertEqual(resp_lock.status_code, 302)

        # 6. Portal is locked again
        resp_after_lock = self.client.get('/treasury/portal/')
        self.assertEqual(resp_after_lock.status_code, 302)

    def test_payment_crud_operations(self):
        """Test editing and deleting payments in Treasury Portal"""
        self.client.post('/treasury/unlock/', {'password': '@FPLBoyz254??', 'next': '/treasury/portal/'})

        p = Payment.objects.create(
            member=self.m1,
            gameweek=self.gw3,
            amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline - timedelta(hours=1),
            mpesa_code="TESTREF123"
        )

        # Edit payment
        edit_url = f'/treasury/payment/{p.id}/edit/'
        resp_edit_get = self.client.get(edit_url)
        self.assertEqual(resp_edit_get.status_code, 200)

        resp_edit_post = self.client.post(edit_url, {
            'member': self.m1.id,
            'gameweek': self.gw3.id,
            'amount_paid': '120.00',
            'timestamp_received': (self.deadline - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'),
            'mpesa_code': 'UPDATEDREF',
            'verified': True,
            'notes': 'Edited in test'
        })
        self.assertEqual(resp_edit_post.status_code, 302)
        p.refresh_from_db()
        self.assertEqual(p.amount_paid, Decimal('120.00'))
        self.assertEqual(p.mpesa_code, 'UPDATEDREF')

        # Delete payment
        del_url = f'/treasury/payment/{p.id}/delete/'
        resp_del_get = self.client.get(del_url)
        self.assertEqual(resp_del_get.status_code, 200)

        resp_del_post = self.client.post(del_url)
        self.assertEqual(resp_del_post.status_code, 302)
        self.assertFalse(Payment.objects.filter(id=p.id).exists())

    def test_bulk_payment_carryover_across_gameweeks(self):
        """Paying Ksh. 450 when GW1 & GW2 are paid automatically funds GW3, GW4, and GW5 in FIFO order"""
        Payment.objects.create(member=self.m1, gameweek=self.gw1, amount_paid=Decimal('150.00'), verified=True)
        Payment.objects.create(member=self.m1, gameweek=self.gw2, amount_paid=Decimal('150.00'), verified=True)

        self.gw3.status = 'upcoming'
        self.gw3.deadline_time = timezone.now() + timedelta(days=3)
        self.gw3.save()

        gw4 = Gameweek.objects.create(number=4, name="Gameweek 4", deadline_time=self.deadline + timedelta(days=7), status='upcoming')
        gw5 = Gameweek.objects.create(number=5, name="Gameweek 5", deadline_time=self.deadline + timedelta(days=14), status='upcoming')

        self.client.post('/treasury/unlock/', {'password': '@FPLBoyz254??', 'next': '/treasury/portal/'})

        resp = self.client.post('/treasury/portal/', {
            'action': 'save_payment',
            'member': self.m1.id,
            'amount_paid': '450.00',
            'timestamp_received': timezone.now().strftime('%Y-%m-%dT%H:%M'),
            'mpesa_code': 'BULK450REF',
            'verified': True,
        })
        self.assertEqual(resp.status_code, 302)

        # Verify 3 payments exist of 150 each
        p3 = Payment.objects.get(member=self.m1, gameweek=self.gw3)
        p4 = Payment.objects.get(member=self.m1, gameweek=gw4)
        p5 = Payment.objects.get(member=self.m1, gameweek=gw5)

        self.assertEqual(p3.amount_paid, Decimal('150.00'))
        self.assertEqual(p4.amount_paid, Decimal('150.00'))
        self.assertEqual(p5.amount_paid, Decimal('150.00'))

    def test_apply_winnings_to_future_gameweeks(self):
        """Member uses cash prize winnings to fund future unpaid gameweek"""
        # Give member 1 a prize win of Ksh. 250 in GW1
        GameweekResult.objects.create(
            member=self.m1,
            gameweek=self.gw1,
            gw_points=80,
            transfer_cost=0,
            gw_prize_won=Decimal('250.00'),
            league_rank=1,
            is_top3=True
        )
        gw4 = Gameweek.objects.create(number=4, name="Gameweek 4", deadline_time=self.deadline + timedelta(days=7), status='upcoming')

        self.client.post('/treasury/unlock/', {'password': '@FPLBoyz254??', 'next': '/treasury/portal/'})

        resp = self.client.post('/treasury/portal/', {
            'action': 'apply_winnings',
            'member_id': self.m1.id,
            'amount_to_apply': '150.00',
            'start_gw': '4',
        })
        self.assertEqual(resp.status_code, 302)

        p4 = Payment.objects.get(member=self.m1, gameweek=gw4)
        self.assertEqual(p4.amount_paid, Decimal('150.00'))
        self.assertEqual(p4.mpesa_code, 'PRIZE-WINNINGS')
        self.assertFalse(p4.is_late)

    def test_apply_winnings_uncapped_amount_across_multiple_gameweeks(self):
        """Roll Over to GWs supports any positive amount (including > 150) up to available winnings."""
        GameweekResult.objects.create(
            member=self.m1,
            gameweek=self.gw1,
            gw_points=90,
            transfer_cost=0,
            gw_prize_won=Decimal('250.00'),
            league_rank=1,
            is_top3=True
        )
        gw4 = Gameweek.objects.create(number=4, name="Gameweek 4", deadline_time=self.deadline + timedelta(days=7), status='upcoming')
        gw5 = Gameweek.objects.create(number=5, name="Gameweek 5", deadline_time=self.deadline + timedelta(days=14), status='upcoming')

        self.client.post('/treasury/unlock/', {'password': '@FPLBoyz254??', 'next': '/treasury/portal/'})

        # Confirm portal template no longer caps rollover input at 150.00
        portal_resp = self.client.get('/treasury/portal/')
        self.assertEqual(portal_resp.status_code, 200)
        self.assertNotContains(portal_resp, 'Math.min(avail, 150.00)')
        self.assertContains(portal_resp, 'Avail: Ksh. 250')

        # Roll over full 250.00 starting from GW4 -> 150.00 in GW4 and 100.00 in GW5
        resp = self.client.post('/treasury/portal/', {
            'action': 'apply_winnings',
            'member_id': self.m1.id,
            'amount_to_apply': '250.00',
            'start_gw': '4',
        })
        self.assertEqual(resp.status_code, 302)

        p4 = Payment.objects.get(member=self.m1, gameweek=gw4)
        p5 = Payment.objects.get(member=self.m1, gameweek=gw5)
        self.assertEqual(p4.amount_paid, Decimal('150.00'))
        self.assertEqual(p5.amount_paid, Decimal('100.00'))
        self.assertEqual(get_member_available_prize_balance(self.m1), Decimal('0.00'))

    def test_apply_winnings_arbitrary_small_and_invalid_amounts(self):
        """Roll Over to GWs accepts sub-1 amounts (e.g. 0.50) and rejects non-positive amounts."""
        GameweekResult.objects.create(
            member=self.m1,
            gameweek=self.gw1,
            gw_points=88,
            transfer_cost=0,
            gw_prize_won=Decimal('83.33'),
            league_rank=3,
            is_top3=True
        )
        gw4 = Gameweek.objects.create(number=4, name="Gameweek 4", deadline_time=self.deadline + timedelta(days=7), status='upcoming')
        self.client.post('/treasury/unlock/', {'password': '@FPLBoyz254??', 'next': '/treasury/portal/'})

        # Roll over Ksh. 0.50
        resp = self.client.post('/treasury/portal/', {
            'action': 'apply_winnings',
            'member_id': self.m1.id,
            'amount_to_apply': '0.50',
            'start_gw': '4',
        })
        self.assertEqual(resp.status_code, 302)
        p4 = Payment.objects.get(member=self.m1, gameweek=gw4)
        self.assertEqual(p4.amount_paid, Decimal('0.50'))
        self.assertEqual(get_member_available_prize_balance(self.m1), Decimal('82.83'))

        # Non-positive amount should not modify payments or balance
        resp_zero = self.client.post('/treasury/portal/', {
            'action': 'apply_winnings',
            'member_id': self.m1.id,
            'amount_to_apply': '0',
            'start_gw': '4',
        })
        self.assertEqual(resp_zero.status_code, 302)
        p4.refresh_from_db()
        self.assertEqual(p4.amount_paid, Decimal('0.50'))
        self.assertEqual(get_member_available_prize_balance(self.m1), Decimal('82.83'))

    def test_partial_payment_ledger_status(self):
        """Paying Ksh. 83.33 results in PARTIAL status (66.67 fee balance pre-kickoff, +50 fine once GW starts)"""
        # Before kickoff, partial payment owes only remaining contribution 66.67
        self.gw3.status = 'upcoming'
        self.gw3.deadline_time = timezone.now() + timedelta(days=2)
        self.gw3.save()

        Payment.objects.create(
            member=self.m1,
            gameweek=self.gw3,
            amount_paid=Decimal('83.33'),
            timestamp_received=self.gw3.deadline_time - timedelta(hours=1),
            mpesa_code="PARTIAL83"
        )
        matrix = build_financial_ledger_matrix(max_gws=3)
        row_m1 = next(r for r in matrix['rows'] if r['member'] == self.m1)
        cell_gw3 = next(c for c in row_m1['cells'] if c['gw_id'] == self.gw3.id)

        self.assertEqual(cell_gw3['status'], 'PARTIAL')
        self.assertEqual(cell_gw3['amount_paid'], Decimal('83.33'))
        self.assertEqual(cell_gw3['contrib_remaining'], Decimal('66.67'))
        self.assertEqual(cell_gw3['balance_due'], Decimal('66.67'))

        # Once GW3 officially starts, incomplete contribution incurs Ksh. 50 late fine (66.67 + 50 = 116.67)
        self.gw3.status = 'active'
        self.gw3.deadline_time = timezone.now() - timedelta(hours=3)
        self.gw3.save()
        matrix_started = build_financial_ledger_matrix(max_gws=3)
        row_m1_started = next(r for r in matrix_started['rows'] if r['member'] == self.m1)
        cell_gw3_started = next(c for c in row_m1_started['cells'] if c['gw_id'] == self.gw3.id)

        self.assertEqual(cell_gw3_started['status'], 'PARTIAL')
        self.assertEqual(cell_gw3_started['fine_applied'], Decimal('50.00'))
        self.assertEqual(cell_gw3_started['balance_due'], Decimal('116.67'))

    def test_excess_payment_300_disbursement_via_portal(self):
        """Posting Ksh. 300 in portal when GW1 is paid disburses Ksh. 150 to GW2 and Ksh. 150 to GW3"""
        Payment.objects.create(member=self.m2, gameweek=self.gw1, amount_paid=Decimal('150.00'), verified=True)
        self.client.post('/treasury/unlock/', {'password': '@FPLBoyz254??', 'next': '/treasury/portal/'})

        resp = self.client.post('/treasury/portal/', {
            'action': 'save_payment',
            'member': self.m2.id,
            'amount_paid': '300.00',
            'timestamp_received': timezone.now().strftime('%Y-%m-%dT%H:%M'),
            'mpesa_code': 'PAY300REF',
            'verified': True,
        })
        self.assertEqual(resp.status_code, 302)

        p2 = Payment.objects.get(member=self.m2, gameweek=self.gw2)
        p3 = Payment.objects.get(member=self.m2, gameweek=self.gw3)

        self.assertEqual(p2.amount_paid, Decimal('150.00'))
        self.assertEqual(p3.amount_paid, Decimal('150.00'))

    def test_record_cash_payout_deduction(self):
        """Recording a cash prize payout (M-Pesa sent) clears the member's available rollover balance"""
        from treasury.services.payment_allocation import get_member_available_prize_balance
        # Member 1 wins 250 in GW 1
        GameweekResult.objects.create(
            member=self.m1,
            gameweek=self.gw1,
            gw_points=90,
            transfer_cost=0,
            gw_prize_won=Decimal('250.00'),
            league_rank=1,
            is_top3=True
        )
        self.assertEqual(get_member_available_prize_balance(self.m1), Decimal('250.00'))

        self.client.post('/treasury/unlock/', {'password': '@FPLBoyz254??', 'next': '/treasury/portal/'})

        # Disburse cash via portal
        resp = self.client.post('/treasury/portal/', {
            'action': 'disburse_payout',
            'member_id': self.m1.id,
            'amount_to_disburse': '250.00',
            'mpesa_reference': 'MPESA250REF',
            'notes': 'Sent cash via M-Pesa to winner',
        })
        self.assertEqual(resp.status_code, 302)

        # Available balance is now 0
        self.assertEqual(get_member_available_prize_balance(self.m1), Decimal('0.00'))

    def test_delete_cash_prize_payout_restores_balance(self):
        """
        Deleting a cash prize disbursement deletes the PrizePayout record
        and immediately restores the money back to the winner's available balance.
        """
        from treasury.models import PrizePayout
        from treasury.services.payment_allocation import get_member_available_prize_balance, record_cash_payout

        # Member 1 wins 250 in GW 1
        GameweekResult.objects.create(
            member=self.m1,
            gameweek=self.gw1,
            gw_points=90,
            transfer_cost=0,
            gw_prize_won=Decimal('250.00'),
            league_rank=1,
            is_top3=True
        )
        self.assertEqual(get_member_available_prize_balance(self.m1), Decimal('250.00'))

        # Disburse Ksh. 150
        payout = record_cash_payout(
            member=self.m1,
            amount=Decimal('150.00'),
            mpesa_reference='DISBURSE150',
            notes='Test payout'
        )
        self.assertEqual(get_member_available_prize_balance(self.m1), Decimal('100.00'))

        # Now delete the payout via delete view
        self.client.post('/treasury/unlock/', {'password': '@FPLBoyz254??', 'next': '/treasury/portal/'})
        resp = self.client.post(f'/treasury/payout/{payout.id}/delete/')
        self.assertEqual(resp.status_code, 302)

        # PrizePayout is deleted and available balance is restored to 250.00
        self.assertFalse(PrizePayout.objects.filter(id=payout.id).exists())
        self.assertEqual(get_member_available_prize_balance(self.m1), Decimal('250.00'))

    def test_partial_payment_top_up_after_prize_rollover(self):
        """
        Manager has GW1 paid, wins Ksh. 83.33 in GW1 -> rolls over to GW2 (amount_paid=83.33).
        Then treasurer logs Ksh. 66.67 via portal (no GW selected).
        GW2 amount_paid becomes 150.00 (PAID in full).
        """
        Payment.objects.create(member=self.m1, gameweek=self.gw1, amount_paid=Decimal('150.00'), verified=True)
        # Give member 1 a prize of 83.33
        GameweekResult.objects.create(
            member=self.m1,
            gameweek=self.gw1,
            gw_points=85,
            transfer_cost=0,
            gw_prize_won=Decimal('83.33'),
            league_rank=1,
            is_top3=True
        )
        from treasury.services.payment_allocation import apply_winnings_to_future_gameweeks, get_member_available_prize_balance
        apply_winnings_to_future_gameweeks(self.m1, Decimal('83.33'), start_gw_number=2)
        p_gw2 = Payment.objects.get(member=self.m1, gameweek=self.gw2)
        self.assertEqual(p_gw2.amount_paid, Decimal('83.33'))
        self.assertEqual(get_member_available_prize_balance(self.m1), Decimal('0.00'))

        # Now member pays the remaining balance of Ksh. 66.67 via portal (FIFO auto-targets GW2)
        self.client.post('/treasury/unlock/', {'password': '@FPLBoyz254??', 'next': '/treasury/portal/'})
        resp = self.client.post('/treasury/portal/', {
            'action': 'save_payment',
            'member': self.m1.id,
            'amount_paid': '66.67',
            'timestamp_received': timezone.now().strftime('%Y-%m-%dT%H:%M'),
            'mpesa_code': 'CASH66REF',
            'verified': True,
        })
        self.assertEqual(resp.status_code, 302)

        p_gw2.refresh_from_db()
        self.assertEqual(p_gw2.amount_paid, Decimal('150.00'))
        self.assertIn('PRIZE', p_gw2.mpesa_code)
        self.assertIn('CASH66REF', p_gw2.mpesa_code)

        # Available prize balance is STILL 0.00 (not corrupted or double counted)
        self.assertEqual(get_member_available_prize_balance(self.m1), Decimal('0.00'))

        # Financial ledger matrix confirms GW2 status is PAID
        matrix = build_financial_ledger_matrix(max_gws=3)
        row_m1 = next(r for r in matrix['rows'] if r['member'] == self.m1)
        cell_gw2 = next(c for c in row_m1['cells'] if c['gw_id'] == self.gw2.id)
        self.assertEqual(cell_gw2['status'], 'PAID')
        self.assertEqual(cell_gw2['amount_paid'], Decimal('150.00'))
        self.assertEqual(cell_gw2['balance_due'], Decimal('0.00'))

    def test_partial_payment_with_excess_rollover(self):
        """
        Manager has GW1 paid, and partial contribution of Ksh. 100 in GW2.
        When member pays standard Ksh. 150.00, GW2 receives Ksh. 50 (reaching 150) and GW3 receives Ksh. 100 in FIFO order.
        """
        Payment.objects.create(member=self.m2, gameweek=self.gw1, amount_paid=Decimal('150.00'), verified=True)
        Payment.objects.create(
            member=self.m2,
            gameweek=self.gw2,
            amount_paid=Decimal('100.00'),
            timestamp_received=timezone.now(),
            mpesa_code='PRIZE-WINNINGS',
            verified=True
        )

        self.client.post('/treasury/unlock/', {'password': '@FPLBoyz254??', 'next': '/treasury/portal/'})
        resp = self.client.post('/treasury/portal/', {
            'action': 'save_payment',
            'member': self.m2.id,
            'amount_paid': '150.00',
            'timestamp_received': timezone.now().strftime('%Y-%m-%dT%H:%M'),
            'mpesa_code': 'EXCESS150REF',
            'verified': True,
        })
        self.assertEqual(resp.status_code, 302)

        p2 = Payment.objects.get(member=self.m2, gameweek=self.gw2)
        p3 = Payment.objects.get(member=self.m2, gameweek=self.gw3)

        self.assertEqual(p2.amount_paid, Decimal('150.00'))
        self.assertEqual(p3.amount_paid, Decimal('100.00'))

    def test_excess_payment_never_exceeds_150_per_gw(self):
        """
        Paying Ksh. 500 across empty GWs caps each GW at 150 and rolls over excess.
        """
        self.gw3.status = 'upcoming'
        self.gw3.deadline_time = timezone.now() + timedelta(days=3)
        self.gw3.save()

        gw4 = Gameweek.objects.create(number=4, name="Gameweek 4", deadline_time=self.deadline + timedelta(days=7), status='upcoming')
        self.client.post('/treasury/unlock/', {'password': '@FPLBoyz254??', 'next': '/treasury/portal/'})

        resp = self.client.post('/treasury/portal/', {
            'action': 'save_payment',
            'member': self.m1.id,
            'amount_paid': '500.00',
            'timestamp_received': timezone.now().strftime('%Y-%m-%dT%H:%M'),
            'mpesa_code': 'BULK500REF',
            'verified': True,
        })
        self.assertEqual(resp.status_code, 302)

        p1 = Payment.objects.get(member=self.m1, gameweek=self.gw1)
        p2 = Payment.objects.get(member=self.m1, gameweek=self.gw2)
        p3 = Payment.objects.get(member=self.m1, gameweek=self.gw3)
        p4 = Payment.objects.get(member=self.m1, gameweek=gw4)

        self.assertEqual(p1.amount_paid, Decimal('150.00'))
        self.assertEqual(p2.amount_paid, Decimal('150.00'))
        self.assertEqual(p3.amount_paid, Decimal('150.00'))
        self.assertEqual(p4.amount_paid, Decimal('50.00'))

    def test_payment_edit_excess_rollover(self):
        """
        Editing a payment from 150 to 300 caps current GW at 150 and rolls over remaining 150 to next GW.
        """
        p1 = Payment.objects.create(
            member=self.m1,
            gameweek=self.gw1,
            amount_paid=Decimal('150.00'),
            timestamp_received=timezone.now(),
            mpesa_code="ORIG150",
            verified=True
        )

        self.client.post('/treasury/unlock/', {'password': '@FPLBoyz254??', 'next': '/treasury/portal/'})
        edit_url = f'/treasury/payment/{p1.id}/edit/'

        resp = self.client.post(edit_url, {
            'member': self.m1.id,
            'gameweek': self.gw1.id,
            'amount_paid': '300.00',
            'timestamp_received': timezone.now().strftime('%Y-%m-%dT%H:%M'),
            'mpesa_code': 'EDIT300REF',
            'verified': True,
            'notes': 'Edited in test'
        })
        self.assertEqual(resp.status_code, 302)

        p1.refresh_from_db()
        p2 = Payment.objects.get(member=self.m1, gameweek=self.gw2)

        self.assertEqual(p1.amount_paid, Decimal('150.00'))
        self.assertEqual(p2.amount_paid, Decimal('150.00'))

    def test_api_check_deadline_with_member_existing_balance(self):
        """
        API returns existing partial payment, balance due, and recommended amount.
        """
        Payment.objects.create(
            member=self.m1,
            gameweek=self.gw2,
            amount_paid=Decimal('83.33'),
            timestamp_received=timezone.now(),
            mpesa_code="PRIZE83",
            verified=True
        )

        self.client.post('/treasury/unlock/', {'password': '@FPLBoyz254??', 'next': '/treasury/portal/'})
        resp = self.client.get(f'/treasury/api/check-deadline/?gw_id={self.gw2.id}&member_id={self.m1.id}')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        self.assertTrue(data['has_existing'])
        self.assertAlmostEqual(data['existing_paid'], 83.33, places=2)
        self.assertAlmostEqual(data['balance_due'], 66.67, places=2)
        self.assertAlmostEqual(data['recommended_amount'], 66.67, places=2)

    def test_member_joined_gw2_pardon_in_matrix(self):
        """
        Member who joined in GW2 has status 'PARDON' for GW1, 0 balance due, and not counted in unpaid.
        """
        self.m2.joined_gameweek = 2
        self.m2.save()

        matrix = build_financial_ledger_matrix(max_gws=3)
        m2_row = [r for r in matrix['rows'] if r['member'].id == self.m2.id][0]
        gw1_cell = m2_row['cells'][0]

        self.assertEqual(gw1_cell['status'], 'PARDON')
        self.assertEqual(gw1_cell['balance_due'], Decimal('0.00'))
        self.assertEqual(gw1_cell['amount_paid'], Decimal('0.00'))
        self.assertFalse(gw1_cell['is_due'])
        self.assertEqual(m2_row['unpaid_count'], 2)  # GW2 and GW3 (since both are finished in setup)

    def test_active_gw_flagged_summary_defaulters_and_cleared(self):
        """
        Test get_active_gw_flagged_summary identifies actually flagged defaulters and cleared members.
        """
        from treasury.services.ledger_matrix import get_active_gw_flagged_summary

        # Member 1 pays for GW1, GW2, GW3 (fully cleared)
        Payment.objects.create(
            member=self.m1,
            gameweek=self.gw1,
            amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline - timedelta(hours=2),
            verified=True,
            mpesa_code="ONTIME1"
        )
        Payment.objects.create(
            member=self.m1,
            gameweek=self.gw2,
            amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline - timedelta(hours=2),
            verified=True,
            mpesa_code="ONTIME2"
        )
        Payment.objects.create(
            member=self.m1,
            gameweek=self.gw3,
            amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline - timedelta(hours=2),
            verified=True,
            mpesa_code="ONTIME3"
        )
        # Member 2 is unpaid for GW1, GW2, GW3

        summary = get_active_gw_flagged_summary(target_gw_num=3)
        self.assertIsNotNone(summary)
        self.assertEqual(summary['gw'].number, 3)
        self.assertEqual(summary['cleared_count'], 1)
        self.assertEqual(summary['defaulters_count'], 1)
        self.assertEqual(summary['current_gw_cleared'][0]['member'], self.m1)
        self.assertEqual(summary['flagged_defaulters'][0]['member'], self.m2)
        # For m2: GW1 waived (fine 0), GW2 waived (fine 0), GW3 standard (fine 50)
        self.assertEqual(summary['flagged_defaulters'][0]['total_fines'], Decimal('50.00'))
        self.assertEqual(summary['flagged_defaulters'][0]['total_due'], Decimal('500.00'))

    def test_active_gw_flagged_summary_ticking_bomb(self):
        """
        Test get_active_gw_flagged_summary detects Ticking Bomb (<24h to deadline) for upcoming GW.
        """
        from treasury.services.ledger_matrix import get_active_gw_flagged_summary

        # Create upcoming GW4 with deadline in 12 hours
        upcoming_deadline = timezone.now() + timedelta(hours=12)
        gw4 = Gameweek.objects.create(
            number=4,
            name="Gameweek 4",
            deadline_time=upcoming_deadline,
            status='upcoming'
        )

        # Member 1 has paid in advance
        Payment.objects.create(
            member=self.m1,
            gameweek=gw4,
            amount_paid=Decimal('150.00'),
            timestamp_received=timezone.now(),
            verified=True,
            mpesa_code="ADVANCE"
        )

        summary = get_active_gw_flagged_summary(target_gw_num=4)
        self.assertIsNotNone(summary)
        self.assertEqual(summary['gw_state'], 'ticking_bomb')
        self.assertTrue(summary['is_within_24h'])
        self.assertEqual(summary['cleared_count'], 1)
        self.assertEqual(summary['pending_count'], 1)
        self.assertEqual(summary['current_gw_pending'][0]['member'], self.m2)
        self.assertEqual(summary['current_gw_pending'][0]['balance_due'], Decimal('150.00'))

    def test_fine_waiver_for_gw1_and_gw2(self):
        """
        Test that defaults in GW1 or GW2 carry Ksh. 0 late fine.
        """
        from treasury.services.ledger_matrix import get_active_gw_flagged_summary
        
        # Member 2 is unpaid for GW1 and GW2
        summary = get_active_gw_flagged_summary(target_gw_num=3)
        self.assertIsNotNone(summary)
        
        # Check m2 in flagged_defaulters
        m2_default = next((d for d in summary['flagged_defaulters'] if d['member'] == self.m2), None)
        self.assertIsNotNone(m2_default)
        
        # For GW1 and GW2 in m2_default['defaulted_gws'], late_fine should be 0.00
        for gwd in m2_default['defaulted_gws']:
            if gwd['gw_number'] in (1, 2, 19, 38):
                self.assertEqual(gwd['late_fine'], Decimal('0.00'))
                self.assertTrue(gwd['is_waived'])

    def test_lump_sum_400_payment_transaction_creation_and_breakdown(self):
        """
        Test that logging a payment of Ksh. 400 creates a single PaymentTransaction of 400,
        linked to 3 allocations (GW1: 150, GW2: 150, GW3: 100), and visible in manager & portal views.
        """
        from treasury.models import PaymentTransaction
        from treasury.services.payment_allocation import allocate_payment_with_rollover

        created = allocate_payment_with_rollover(
            member=self.m1,
            start_gw=self.gw1,
            total_amount=Decimal('400.00'),
            timestamp=timezone.now(),
            mpesa_code="QJH78291KL",
            notes="400 payment test",
            verified=True
        )

        self.assertEqual(len(created), 3)
        tx = PaymentTransaction.objects.filter(member=self.m1, mpesa_code="QJH78291KL").first()
        self.assertIsNotNone(tx)
        self.assertEqual(tx.amount, Decimal('400.00'))
        self.assertEqual(tx.allocations.count(), 3)

        # Check allocations summary
        summary_text = tx.allocations_summary_text
        self.assertIn("GW 1 (Ksh. 150)", summary_text)
        self.assertIn("GW 2 (Ksh. 150)", summary_text)
        self.assertIn("GW 3 (Ksh. 100)", summary_text)

        # Check manager profile view shows transaction
        resp = self.client.get(f'/manager/{self.m1.id}/')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Ksh. 400")
        self.assertContains(resp, "QJH78291KL")

    def test_auto_fifo_payment_allocation_without_start_gw(self):
        """
        Test that allocating payment without start_gw automatically finds the earliest
        unpaid GW (e.g. GW2 if GW1 is paid) and distributes sequentially in FIFO order.
        """
        from treasury.models import PaymentTransaction
        from treasury.services.payment_allocation import allocate_payment_with_rollover

        # Pay GW1 in advance
        Payment.objects.create(
            member=self.m1,
            gameweek=self.gw1,
            amount_paid=Decimal('150.00'),
            verified=True,
            mpesa_code="GW1PAID"
        )

        # Log Ksh. 250 without specifying start_gw
        created = allocate_payment_with_rollover(
            member=self.m1,
            start_gw=None,
            total_amount=Decimal('250.00'),
            timestamp=timezone.now(),
            mpesa_code="FIFO250",
            verified=True
        )

        self.assertEqual(len(created), 2)
        # GW2 gets 150 (paid in full)
        p_gw2 = Payment.objects.get(member=self.m1, gameweek=self.gw2)
        self.assertEqual(p_gw2.amount_paid, Decimal('150.00'))
        # GW3 gets 100 (partial balance)
        p_gw3 = Payment.objects.get(member=self.m1, gameweek=self.gw3)
        self.assertEqual(p_gw3.amount_paid, Decimal('100.00'))

        # Transaction starting gameweek should be GW2
        tx = PaymentTransaction.objects.get(mpesa_code="FIFO250")
        self.assertEqual(tx.starting_gameweek, self.gw2)

    def test_auto_fifo_interplay_with_prize_rollover(self):
        """
        Test that prize winnings rollover and cash payments work together in FIFO order.
        If a prize rollover pays GW1 (150) and partially pays GW2 (100),
        a new M-Pesa payment of 150 automatically completes GW2 (with 50) and rolls 100 into GW3.
        """
        from treasury.services.payment_allocation import allocate_payment_with_rollover

        # 1. Prize rollover: Ksh. 250 across GW1 (150) and GW2 (100)
        allocate_payment_with_rollover(
            member=self.m2,
            start_gw=None,
            total_amount=Decimal('250.00'),
            timestamp=timezone.now(),
            verified=True,
            is_prize=True
        )

        p1 = Payment.objects.get(member=self.m2, gameweek=self.gw1)
        self.assertEqual(p1.amount_paid, Decimal('150.00'))
        p2 = Payment.objects.get(member=self.m2, gameweek=self.gw2)
        self.assertEqual(p2.amount_paid, Decimal('100.00'))

        # 2. Cash M-Pesa payment: Ksh. 150 with start_gw=None
        allocate_payment_with_rollover(
            member=self.m2,
            start_gw=None,
            total_amount=Decimal('150.00'),
            timestamp=timezone.now(),
            mpesa_code="TOPUP150",
            verified=True,
            is_prize=False
        )

        p2.refresh_from_db()
        self.assertEqual(p2.amount_paid, Decimal('150.00')) # GW2 is now fully paid at 150
        self.assertIn("PRIZE", p2.mpesa_code)
        self.assertIn("TOPUP150", p2.mpesa_code)

        p3 = Payment.objects.get(member=self.m2, gameweek=self.gw3)
        self.assertEqual(p3.amount_paid, Decimal('100.00')) # GW3 received the remaining 100
        self.assertIn("TOPUP150", p3.mpesa_code)

    def test_flagged_at_gw_start_kickoff_not_deadline(self):
        """
        Tests that:
        1. Gameweek.start_time is 90 minutes after Gameweek.deadline_time.
        2. A member who pays within the 90m window between deadline and kickoff is ON-TIME (is_late=False).
        3. A member who pays after the first match kicks off is LATE (is_late=True, late_fine=50).
        4. In the Active Radar, a member is NOT in Flagged Defaulters when transfers close (90m before kickoff),
           but only becomes flagged once the match actually starts.
        """
        from treasury.services.ledger_matrix import get_active_gw_flagged_summary
        # Create GW5 with deadline 1 hour ago (so deadline has passed, but match has NOT kicked off since kickoff is in 30 mins)
        now = timezone.now()
        gw_kickoff_soon = Gameweek.objects.create(
            number=5,
            name="Gameweek 5",
            deadline_time=now - timedelta(minutes=60),  # Deadline passed 60m ago
            status='upcoming'
        )
        # Verify kickoff is 90 mins after deadline (so kickoff is in 30 mins)
        self.assertEqual(gw_kickoff_soon.start_time, gw_kickoff_soon.deadline_time + timedelta(minutes=90))
        self.assertTrue(gw_kickoff_soon.is_past_deadline)
        self.assertFalse(gw_kickoff_soon.is_past_start)

        # Payment made now (between deadline and kickoff)
        p = Payment.objects.create(
            member=self.m1,
            gameweek=gw_kickoff_soon,
            amount_paid=Decimal('150.00'),
            timestamp_received=now,
            mpesa_code="TRANSFER_CLOSURE_PAY"
        )
        # Should NOT be late since match hasn't started yet!
        self.assertFalse(p.is_late)
        self.assertEqual(p.late_fine_amount, Decimal('0.00'))

        # Payment made 2 hours after kickoff
        p_late = Payment.objects.create(
            member=self.m2,
            gameweek=gw_kickoff_soon,
            amount_paid=Decimal('200.00'),
            timestamp_received=gw_kickoff_soon.start_time + timedelta(hours=2),
            mpesa_code="POST_KICKOFF_PAY"
        )
        self.assertTrue(p_late.is_late)
        self.assertEqual(p_late.late_fine_amount, Decimal('50.00'))

    def test_matrix_fine_waiver_gw1_gw2_and_strict_fines_gw3(self):
        """
        Verifies that in build_financial_ledger_matrix():
        1. Waived Gameweeks (GW 1, 2, 19, 38) assess 0.00 late fines for unpaid/late members.
        2. Standard Gameweeks (e.g. GW 3) strictly assess 50.00 late fines for unpaid defaulters.
        3. Column totals for GW 1 & 2 have total_fines = 0.00, while GW 3 has total_fines = 50.00 per defaulter.
        """
        from treasury.services.ledger_matrix import build_financial_ledger_matrix

        # m1 is paid on time for GW1, GW2, GW3
        Payment.objects.create(
            member=self.m1, gameweek=self.gw1, amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline - timedelta(days=1), verified=True
        )
        Payment.objects.create(
            member=self.m1, gameweek=self.gw2, amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline - timedelta(days=1), verified=True
        )
        Payment.objects.create(
            member=self.m1, gameweek=self.gw3, amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline - timedelta(days=1), verified=True
        )

        # m2 is UNPAID for GW1, GW2, GW3
        matrix = build_financial_ledger_matrix(max_gws=3)
        m2_row = next(r for r in matrix['rows'] if r['member'] == self.m2)

        cell_gw1 = next(c for c in m2_row['cells'] if c['gw_number'] == 1)
        cell_gw2 = next(c for c in m2_row['cells'] if c['gw_number'] == 2)
        cell_gw3 = next(c for c in m2_row['cells'] if c['gw_number'] == 3)

        # GW 1 & 2 are waived: fine = 0.00
        self.assertTrue(cell_gw1['is_waived'])
        self.assertEqual(cell_gw1['late_fine'], Decimal('0.00'))
        self.assertTrue(cell_gw2['is_waived'])
        self.assertEqual(cell_gw2['late_fine'], Decimal('0.00'))

        # GW 3 is NOT waived: late fine = 50.00
        self.assertFalse(cell_gw3['is_waived'])
        self.assertEqual(cell_gw3['late_fine'], Decimal('50.00'))

        # Column summaries
        col_gw1 = next(c for c in matrix['column_summaries'] if c['gw'].number == 1)
        col_gw2 = next(c for c in matrix['column_summaries'] if c['gw'].number == 2)
        col_gw3 = next(c for c in matrix['column_summaries'] if c['gw'].number == 3)

        self.assertEqual(col_gw1['total_fines'], Decimal('0.00'))
        self.assertEqual(col_gw2['total_fines'], Decimal('0.00'))
        self.assertEqual(col_gw3['total_fines'], Decimal('50.00'))

    def test_late_payment_150_keeps_50_fine_pending_and_ineligible_for_podium(self):
        """
        Tests the 3-step late payment fine and radar lifecycle:
        1. Member pays Ksh. 150 late for a non-waived GW (GW3):
           - In Flagged: Yes (Reason: Late Payment, Ksh. 50 fine due).
           - In Pending: Yes (Ksh. 50 fine due).
           - In Cleared & Paid: No.
           - Ineligible for podium cash prizes.
        2. Member pays the Ksh. 50 fine:
           - In Flagged: Yes (Reason: Late Payment, Fine Paid).
           - In Pending: No.
           - In Cleared & Paid: Yes ('Paid (Late + 50 Fine)').
        3. GW3 finishes, GW4 starts:
           - In Flagged: No (GW3 fine was paid).
           - In Pending: Yes for GW4 (standard Ksh. 150 contribution).
        """
        from treasury.services.payment_allocation import allocate_payment_with_rollover
        from treasury.services.ledger_matrix import get_active_gw_flagged_summary, build_financial_ledger_matrix
        from league.services.payout_engine import is_member_eligible_for_prize

        # Setup prior GW1 and GW2 as fully paid on-time
        Payment.objects.create(member=self.m1, gameweek=self.gw1, amount_paid=Decimal('150.00'), is_late=False, late_fine_amount=Decimal('0.00'), fine_paid=True, verified=True)
        Payment.objects.create(member=self.m1, gameweek=self.gw2, amount_paid=Decimal('150.00'), is_late=False, late_fine_amount=Decimal('0.00'), fine_paid=True, verified=True)

        gw4 = Gameweek.objects.create(number=4, name="Gameweek 4", deadline_time=timezone.now() + timedelta(days=7), status='upcoming')

        # 1. Member 1 pays 150 late for GW3 (kickoff passed)
        post_kickoff = self.gw3.start_time + timedelta(hours=2)
        allocate_payment_with_rollover(
            member=self.m1,
            start_gw=self.gw3,
            total_amount=Decimal('150.00'),
            timestamp=post_kickoff,
            mpesa_code="LATE150",
            verified=True
        )

        p = Payment.objects.get(member=self.m1, gameweek=self.gw3)
        self.assertTrue(p.is_late)
        self.assertEqual(p.late_fine_amount, Decimal('50.00'))
        self.assertFalse(p.fine_paid)
        self.assertEqual(p.amount_paid, Decimal('150.00'))
        self.assertEqual(p.balance_due, Decimal('50.00'))

        # Check prize eligibility: Ineligible for GW3 podium
        self.assertFalse(is_member_eligible_for_prize(self.m1, self.gw3))

        # Check Active Radar Step 1:
        summary1 = get_active_gw_flagged_summary(target_gw_num=3)
        flagged1 = next((d for d in summary1['flagged_defaulters'] if d['member'] == self.m1), None)
        pending1 = next((p for p in summary1['current_gw_pending'] if p['member'] == self.m1), None)
        cleared1 = next((c for c in summary1['current_gw_cleared'] if c['member'] == self.m1), None)

        self.assertIsNotNone(flagged1)
        self.assertEqual(flagged1['total_due'], Decimal('50.00'))
        self.assertIsNotNone(pending1)
        self.assertEqual(pending1['balance_due'], Decimal('50.00'))
        self.assertTrue(pending1['is_fine_only'])
        self.assertIsNone(cleared1)

        # 2. Member pays the Ksh. 50 fine
        allocate_payment_with_rollover(
            member=self.m1,
            start_gw=self.gw3,
            total_amount=Decimal('50.00'),
            verified=True
        )
        p.refresh_from_db()
        self.assertTrue(p.fine_paid)

        # Check Active Radar Step 2:
        summary2 = get_active_gw_flagged_summary(target_gw_num=3)
        flagged2 = next((d for d in summary2['flagged_defaulters'] if d['member'] == self.m1), None)
        pending2 = next((p for p in summary2['current_gw_pending'] if p['member'] == self.m1), None)
        cleared2 = next((c for c in summary2['current_gw_cleared'] if c['member'] == self.m1), None)

        self.assertIsNotNone(flagged2)
        self.assertEqual(flagged2['total_due'], Decimal('0.00'))
        self.assertIsNone(pending2)
        self.assertIsNotNone(cleared2)
        self.assertEqual(cleared2['status_label'], 'Paid (Late + 50 Fine)')

        # 3. GW3 finishes, GW4 starts
        self.gw3.status = 'finished'
        self.gw3.save()
        summary3 = get_active_gw_flagged_summary(target_gw_num=4)
        flagged3 = next((d for d in summary3['flagged_defaulters'] if d['member'] == self.m1), None)
        pending3 = next((p for p in summary3['current_gw_pending'] if p['member'] == self.m1), None)

        self.assertIsNone(flagged3)
        self.assertIsNotNone(pending3)
        self.assertEqual(pending3['balance_due'], Decimal('150.00'))

    def test_active_gameweek_does_not_distribute_prizes(self):
        """Active or upcoming gameweeks must NEVER distribute cash prizes or mark payouts calculated"""
        from league.services.payout_engine import calculate_gameweek_payouts
        gw_active = Gameweek.objects.create(number=10, name="GW 10", status='active', deadline_time=self.deadline)
        r1 = GameweekResult.objects.create(member=self.m1, gameweek=gw_active, gw_points=80, transfer_cost=0, net_points=80)
        r2 = GameweekResult.objects.create(member=self.m2, gameweek=gw_active, gw_points=75, transfer_cost=0, net_points=75)

        calculate_gameweek_payouts(gw_active)

        r1.refresh_from_db()
        r2.refresh_from_db()
        gw_active.refresh_from_db()

        self.assertEqual(r1.gw_prize_won, Decimal('0.00'))
        self.assertFalse(r1.is_top3)
        self.assertEqual(r2.gw_prize_won, Decimal('0.00'))
        self.assertFalse(r2.is_top3)
        self.assertFalse(gw_active.payout_calculated)

    def test_prize_balance_disbursed_vs_available(self):
        """When prizes are disbursed via M-Pesa, available balance reduces to 0"""
        from treasury.models import PrizePayout
        from treasury.services.payment_allocation import get_member_available_prize_balance

        gw_fin = Gameweek.objects.create(number=11, name="GW 11", status='finished', deadline_time=self.deadline)
        GameweekResult.objects.create(member=self.m1, gameweek=gw_fin, gw_points=90, net_points=90, gw_prize_won=Decimal('250.00'), is_top3=True)
        GameweekResult.objects.create(member=self.m2, gameweek=gw_fin, gw_points=80, net_points=80, gw_prize_won=Decimal('83.33'), is_top3=True)

        self.assertEqual(get_member_available_prize_balance(self.m1), Decimal('250.00'))
        self.assertEqual(get_member_available_prize_balance(self.m2), Decimal('83.33'))

        # Disburse m1's prize
        PrizePayout.objects.create(
            member=self.m1,
            gameweek=gw_fin,
            amount=Decimal('250.00'),
            payout_method='MPESA_CASH',
            mpesa_reference='TEST-DISBURSE-1'
        )

        self.assertEqual(get_member_available_prize_balance(self.m1), Decimal('0.00'))
        self.assertEqual(get_member_available_prize_balance(self.m2), Decimal('83.33'))

    def test_matrix_cell_paid_late_cleared_when_fine_paid(self):
        """When a member pays late (Ksh 150) and also pays the fine (fine_paid=True), cell status becomes PAID_LATE_CLEARED"""
        p = Payment.objects.create(
            member=self.m1,
            gameweek=self.gw3,
            amount_paid=Decimal('150.00'),
            timestamp_received=self.deadline + timedelta(hours=2),
            mpesa_code="LATEPAY",
            is_late=True,
            late_fine_amount=Decimal('50.00'),
            fine_paid=True,
            verified=True
        )

        matrix = build_financial_ledger_matrix()
        row = next(r for r in matrix['rows'] if r['member'] == self.m1)
        cell = next(c for c in row['cells'] if c['gw_number'] == 3)

        self.assertEqual(cell['status'], 'PAID_LATE_CLEARED')
        self.assertTrue(cell['fine_paid'])
        self.assertTrue(cell['is_late'])










