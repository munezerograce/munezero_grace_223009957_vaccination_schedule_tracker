from django.conf import settings
from django.db import migrations


def protect_tables(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    sql = (settings.BASE_DIR / "supabase" / "enable_rls.sql").read_text(encoding="utf-8")
    for statement in sql.split(";"):
        if statement.strip():
            schema_editor.execute(statement)


class Migration(migrations.Migration):
    dependencies = [("tracker", "0001_initial")]
    operations = [migrations.RunPython(protect_tables)]
