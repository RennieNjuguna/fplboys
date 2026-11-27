from django.core.management.base import BaseCommand
from django.db.models import Sum
from league.models import Member
from treasury.models import PaymentTransaction
from treasury.services.reconciliation import reconcile_financial_ledger, compute_league_ledger
from treasury.services.pot_calculator import get_treasury_summary


class Command(BaseCommand):
    help = "Idempotently reconcile the Financial Ledger chronologically from GW1 to latest GW."

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Audit without persisting repairs to the database.',
        )
        parser.add_argument(
            '--member',
            type=str,
            default=None,
            help='Filter by member ID or partial manager name.',
        )
        parser.add_argument(
            '--log-if-clean',
            action='store_true',
            help='Write an AuditLog entry even when zero adjustments were needed.',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        member_arg = options.get('member')
        log_if_clean = options.get('log_if_clean', False)

        target_member = None
        if member_arg:
            if member_arg.isdigit():
                target_member = Member.objects.filter(pk=int(member_arg)).first()
            if not target_member:
                target_member = Member.objects.filter(manager_name__icontains=member_arg).first()
            if not target_member:
                self.stderr.write(self.style.ERROR(f"Member matching '{member_arg}' not found."))
                return

        result = reconcile_financial_ledger(
            apply_changes=not dry_run,
            member=target_member,
            log_if_clean=log_if_clean,
        )

        mode_label = "DRY RUN" if dry_run else "APPLIED"
        self.stdout.write(f"Financial Ledger Reconciliation [{mode_label}]: {result['repairs_count']} adjustment(s), {len(result['warnings'])} warning(s)")
        for rep in result['repairs']:
            self.stdout.write(f"  * {rep}")
        for warn in result['warnings']:
            self.stderr.write(self.style.WARNING(f"  ! {warn}"))

        if not target_member:
            summary = get_treasury_summary()
            tx_total = PaymentTransaction.objects.filter(verified=True).aggregate(Sum('amount'))['amount__sum'] or 0
            self.stdout.write(
                f"Summary -> Txs: Ksh. {tx_total} | Revenue: Ksh. {summary['total_revenue_collected']} "
                f"(Contrib: {summary['total_contrib_collected']} + Fines Pd: {summary['bbq_fines_portion']}) | "
                f"Overdue: Ksh. {summary['outstanding_dues']} | Advance: Ksh. {summary['advance_credit']}"
            )
