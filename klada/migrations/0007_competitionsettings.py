from django.db import migrations, models


def create_competition_settings(apps, schema_editor):
    CompetitionSettings = apps.get_model("klada", "CompetitionSettings")
    CompetitionSettings.objects.using(schema_editor.connection.alias).get_or_create(
        pk=1,
        defaults={"start_year": 2025},
    )


class Migration(migrations.Migration):
    dependencies = [
        ("klada", "0006_orissyncjob"),
    ]

    operations = [
        migrations.CreateModel(
            name="CompetitionSettings",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "start_year",
                    models.PositiveSmallIntegerField(
                        help_text=(
                            "Výsledky z dřívějších let se nezapočítají do pořadí ani "
                            "statistik. Změna roku nemění uložené výsledky ani klády."
                        ),
                        verbose_name="počáteční rok soutěže",
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="upraveno"),
                ),
            ],
            options={
                "verbose_name": "nastavení soutěže",
                "verbose_name_plural": "nastavení soutěže",
            },
        ),
        migrations.RunPython(create_competition_settings, migrations.RunPython.noop),
    ]
