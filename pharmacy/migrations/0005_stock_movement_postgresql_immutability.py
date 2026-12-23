from django.db import migrations


def install_stock_movement_immutability(apps, schema_editor):
    """Protect the append-only ledger even when SQL bypasses Django ORM."""
    if schema_editor.connection.vendor != "postgresql":
        return

    table = schema_editor.quote_name("pharmacy_stockmovement")
    schema_editor.execute(
        """
        CREATE OR REPLACE FUNCTION pharmacy_reject_stock_movement_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION
                'Stock movement ledger is append-only; record a correcting movement instead.'
                USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    schema_editor.execute(
        f"""
        CREATE TRIGGER pharmacy_stock_movement_immutable
        BEFORE UPDATE OR DELETE ON {table}
        FOR EACH ROW
        EXECUTE FUNCTION pharmacy_reject_stock_movement_mutation();
        """
    )


def remove_stock_movement_immutability(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return

    table = schema_editor.quote_name("pharmacy_stockmovement")
    schema_editor.execute(
        f"DROP TRIGGER IF EXISTS pharmacy_stock_movement_immutable ON {table};"
    )
    schema_editor.execute(
        "DROP FUNCTION IF EXISTS pharmacy_reject_stock_movement_mutation();"
    )


class Migration(migrations.Migration):
    dependencies = [("pharmacy", "0004_stock_movement_ledger")]

    operations = [
        migrations.RunPython(
            install_stock_movement_immutability,
            reverse_code=remove_stock_movement_immutability,
        ),
    ]
