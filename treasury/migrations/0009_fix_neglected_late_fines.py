from django.db import migrations


from django.db import migrations


def run_fix_neglected_fines(apps, schema_editor):
    # Guard against schema drift on fresh DBs migrating 0009 -> 0010:
    # Live models after 0010 include new columns (e.g. fine_waived) that are added in 0010.
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        cols = {
            c.name
            for c in connection.introspection.get_table_description(cursor, 'treasury_payment')
        }
    if 'fine_waived' not in cols:
        return

    from treasury.services.payment_allocation import audit_and_fix_neglected_fines
    audit_and_fix_neglected_fines()


def reverse_fix(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('treasury', '0008_transactionallocation_allocation_type'),
    ]

    operations = [
        migrations.RunPython(run_fix_neglected_fines, reverse_fix),
    ]
