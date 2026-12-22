from django.db import migrations, models
import django.core.validators
from django.utils import timezone


def create_existing_competition_entries(apps, schema_editor):
    Player = apps.get_model("klada", "Player")
    Event = apps.get_model("klada", "Event")
    CompetitionEntry = apps.get_model("klada", "CompetitionEntry")
    CompetitionSettings = apps.get_model("klada", "CompetitionSettings")
    database = schema_editor.connection.alias

    settings_row = CompetitionSettings.objects.using(database).first()
    start_year = settings_row.start_year if settings_row else timezone.localdate().year
    years = set(
        Event.objects.using(database)
        .exclude(event_date__isnull=True)
        .values_list("event_date__year", flat=True)
        .distinct()
    )
    years.add(timezone.localdate().year)
    years = sorted(year for year in years if year >= start_year)

    for player in Player.objects.using(database).filter(is_active=True).iterator():
        CompetitionEntry.objects.using(database).bulk_create(
            [
                CompetitionEntry(
                    player_id=player.pk,
                    year=year,
                    in_competition=True,
                )
                for year in years
            ],
            ignore_conflicts=True,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("klada", "0007_competitionsettings"),
    ]

    operations = [
        migrations.CreateModel(
            name="CompetitionEntry",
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
                ("year", models.PositiveSmallIntegerField(verbose_name="soutěžní rok")),
                (
                    "in_competition",
                    models.BooleanField(default=True, verbose_name="zařazen do soutěže"),
                ),
                (
                    "player",
                    models.ForeignKey(
                        on_delete=models.deletion.CASCADE,
                        related_name="competition_entries",
                        to="klada.player",
                        verbose_name="kládič",
                    ),
                ),
            ],
            options={
                "verbose_name": "účast v soutěži",
                "verbose_name_plural": "účasti v soutěži",
                "ordering": ["-year", "player__last_name", "player__first_name"],
            },
        ),
        migrations.AddConstraint(
            model_name="competitionentry",
            constraint=models.UniqueConstraint(
                fields=("player", "year"), name="unique_player_competition_year"
            ),
        ),
        migrations.AddField(
            model_name="competitionsettings",
            name="minimum_races_per_year",
            field=models.PositiveSmallIntegerField(
                default=5,
                help_text=(
                    "Počítají se nastoupené závody v kategoriích s alespoň třemi "
                    "účastníky soutěže. Toto minimum ovlivňuje pouze roční pořadí."
                ),
                validators=[django.core.validators.MinValueValidator(1)],
                verbose_name="minimum závodů pro pořadí",
            ),
        ),
        migrations.RunPython(
            create_existing_competition_entries, migrations.RunPython.noop
        ),
        migrations.RemoveField(model_name="player", name="is_active"),
    ]
