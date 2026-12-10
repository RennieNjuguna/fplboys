from django.db import migrations


def run_fix_prize_rollover_fines(apps, schema_editor):
    """
    Reconcile historical payments and reverse any erroneous late fines assessed on
    prize rollover contributions (reallocating freed funds forward cleanly).
    """
    from treasury.models import (
        Payment,
        PaymentTransaction,
        TransactionAllocation,
        PrizePayout,
        MemberGameweekExemption,
    )

    connection = schema_editor.connection
    with connection.cursor() as cursor:
        existing_tables = set(connection.introspection.table_names(cursor))
        for model_cls in (
            Payment,
            PaymentTransaction,
            TransactionAllocation,
            PrizePayout,
            MemberGameweekExemption,
        ):
            table = model_cls._meta.db_table
            if table not in existing_tables:
                return
            db_cols = {
                c.name for c in connection.introspection.get_table_description(cursor, table)
            }
            model_cols = {f.column for f in model_cls._meta.local_concrete_fields}
            if not model_cols.issubset(db_cols):
                return

    from treasury.services.reconciliation import reconcile_financial_ledger
    reconcile_financial_ledger(apply_changes=True)


class Migration(migrations.Migration):

    dependencies = [
        ('treasury', '0010_auto_20261127_2257'),
    ]

    operations = [
        migrations.RunPython(run_fix_prize_rollover_fines, migrations.RunPython.noop),
    ]
