from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("klada", "0008_season_qualification"),
    ]

    operations = [
        migrations.AddField(
            model_name="orissyncjob",
            name="player",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="oris_sync_jobs",
                to="klada.player",
                verbose_name="kládič",
            ),
        ),
    ]
