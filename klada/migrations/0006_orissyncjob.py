import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("klada", "0005_event_exclude_from_klada"),
    ]

    operations = [
        migrations.CreateModel(
            name="OrisSyncJob",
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
                    "source",
                    models.CharField(
                        choices=[("manual", "Ruční"), ("scheduled", "Automatická")],
                        max_length=12,
                        verbose_name="spuštění",
                    ),
                ),
                (
                    "scheduled_for",
                    models.DateField(
                        blank=True,
                        null=True,
                        unique=True,
                        verbose_name="plánovaný den",
                    ),
                ),
                ("date_from", models.DateField(verbose_name="od data")),
                ("date_to", models.DateField(verbose_name="do data")),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("queued", "Ve frontě"),
                            ("running", "Probíhá"),
                            ("succeeded", "Dokončeno"),
                            ("partial", "Dokončeno s chybami"),
                            ("failed", "Selhalo"),
                        ],
                        default="queued",
                        max_length=12,
                        verbose_name="stav",
                    ),
                ),
                (
                    "active_scope",
                    models.CharField(
                        default="oris-ingestion", editable=False, max_length=24
                    ),
                ),
                (
                    "celery_task_id",
                    models.CharField(blank=True, max_length=100, verbose_name="ID úlohy"),
                ),
                (
                    "progress_message",
                    models.CharField(blank=True, max_length=250, verbose_name="průběh"),
                ),
                (
                    "counters",
                    models.JSONField(blank=True, default=dict, verbose_name="souhrn"),
                ),
                ("error_summary", models.TextField(blank=True, verbose_name="chyby")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="vytvořeno")),
                (
                    "started_at",
                    models.DateTimeField(blank=True, null=True, verbose_name="zahájeno"),
                ),
                (
                    "finished_at",
                    models.DateTimeField(blank=True, null=True, verbose_name="dokončeno"),
                ),
                (
                    "requested_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="oris_sync_jobs",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="spustil",
                    ),
                ),
            ],
            options={
                "verbose_name": "synchronizace ORIS",
                "verbose_name_plural": "synchronizace ORIS",
                "ordering": ["-created_at"],
            },
        ),
        migrations.AddConstraint(
            model_name="orissyncjob",
            constraint=models.UniqueConstraint(
                condition=models.Q(("status__in", ["queued", "running"])),
                fields=("active_scope",),
                name="one_active_oris_sync_job",
            ),
        ),
    ]
