from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Player(models.Model):
    registration_number = models.CharField(
        "registrační číslo", max_length=20, unique=True
    )
    oris_id = models.PositiveBigIntegerField("ORIS ID", unique=True)
    first_name = models.CharField("jméno", max_length=100, blank=True)
    last_name = models.CharField("příjmení", max_length=100, blank=True)
    nickname = models.CharField("přezdívka", max_length=50, blank=True)
    created_at = models.DateTimeField("vytvořeno", auto_now_add=True)
    updated_at = models.DateTimeField("upraveno", auto_now=True)

    class Meta:
        ordering = ["last_name", "first_name", "registration_number"]
        verbose_name = "kládič"
        verbose_name_plural = "kládiči"

    def __str__(self):
        name = " ".join(part for part in (self.first_name, self.last_name) if part)
        return f"{name} ({self.registration_number})" if name else self.registration_number


class Event(models.Model):
    oris_id = models.PositiveBigIntegerField("ORIS ID závodu", unique=True)
    name = models.CharField("název závodu", max_length=250)
    event_date = models.DateField("datum závodu", null=True, blank=True)
    oris_discipline_id = models.PositiveSmallIntegerField(
        "ORIS ID disciplíny", null=True, blank=True
    )
    discipline_name = models.CharField("disciplína", max_length=100, blank=True)
    exclude_from_klada = models.BooleanField(
        "vyřadit z Klády",
        default=False,
        help_text=(
            "Ruční výjimka. Vyřazenému závodu se nebudou přidělovat klády ani "
            "stahovat výsledky; disciplíny vyloučené podle ORISu zůstávají vyloučené."
        ),
    )
    created_at = models.DateTimeField("vytvořeno", auto_now_add=True)
    updated_at = models.DateTimeField("upraveno", auto_now=True)

    class Meta:
        ordering = ["-event_date", "name"]
        verbose_name = "závod"
        verbose_name_plural = "závody"

    def __str__(self):
        return f"{self.event_date}: {self.name}" if self.event_date else self.name


class CompetitionEntry(models.Model):
    player = models.ForeignKey(
        Player,
        on_delete=models.CASCADE,
        related_name="competition_entries",
        verbose_name="kládič",
    )
    year = models.PositiveSmallIntegerField("soutěžní rok")
    in_competition = models.BooleanField("zařazen do soutěže", default=True)

    class Meta:
        ordering = ["-year", "player__last_name", "player__first_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["player", "year"], name="unique_player_competition_year"
            )
        ]
        verbose_name = "účast v soutěži"
        verbose_name_plural = "účasti v soutěži"

    def __str__(self):
        state = "v soutěži" if self.in_competition else "mimo soutěž"
        return f"{self.player} – {self.year} ({state})"


class Category(models.Model):
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="categories", verbose_name="závod"
    )
    oris_class_id = models.PositiveBigIntegerField("ORIS ID kategorie")
    name = models.CharField("kategorie", max_length=100)

    class Meta:
        ordering = ["event", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "oris_class_id"], name="unique_oris_class_per_event"
            )
        ]
        verbose_name = "kategorie závodu"
        verbose_name_plural = "kategorie závodů"

    def __str__(self):
        return f"{self.name} – {self.event}"


class Result(models.Model):
    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name="results",
        verbose_name="kategorie",
    )
    player = models.ForeignKey(
        Player,
        on_delete=models.PROTECT,
        related_name="results",
        verbose_name="kládič",
    )
    started = models.BooleanField("nastoupil", null=True, blank=True)
    status_raw = models.CharField("stav z ORIS", max_length=50, blank=True)
    elapsed_seconds = models.PositiveIntegerField(
        "čas v sekundách", null=True, blank=True
    )
    place = models.PositiveIntegerField("pořadí", null=True, blank=True)
    created_at = models.DateTimeField("vytvořeno", auto_now_add=True)
    updated_at = models.DateTimeField("upraveno", auto_now=True)

    class Meta:
        ordering = ["category", "place", "player__last_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["category", "player"], name="unique_player_result_per_category"
            )
        ]
        verbose_name = "výsledek"
        verbose_name_plural = "výsledky"

    def __str__(self):
        return f"{self.player} – {self.category}"


class KladaAward(models.Model):
    class Reason(models.TextChoices):
        DISQUALIFIED = "disqualified", "Diskvalifikace"
        SLOWEST_TIME = "slowest_time", "Nejdelší platný čas"

    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name="awards",
        verbose_name="kategorie",
    )
    player = models.ForeignKey(
        Player,
        on_delete=models.PROTECT,
        related_name="klada_awards",
        verbose_name="kládič",
    )
    reason = models.CharField("důvod", max_length=20, choices=Reason.choices)
    created_at = models.DateTimeField("uděleno", auto_now_add=True)

    class Meta:
        ordering = ["category__event__event_date", "category__name", "player__last_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["category", "player", "reason"],
                name="unique_klada_award_per_reason",
            )
        ]
        verbose_name = "kláda"
        verbose_name_plural = "klády"

    def __str__(self):
        return f"{self.player} – {self.get_reason_display()} ({self.category})"


class CompetitionSettings(models.Model):
    start_year = models.PositiveSmallIntegerField(
        "počáteční rok soutěže",
        help_text=(
            "Výsledky z dřívějších let se nezapočítají do pořadí ani statistik. "
            "Změna roku nemění uložené výsledky ani klády."
        ),
    )
    minimum_races_per_year = models.PositiveSmallIntegerField(
        "minimum závodů pro pořadí",
        default=5,
        validators=[MinValueValidator(1)],
        help_text=(
            "Počítají se nastoupené závody v kategoriích s alespoň třemi "
            "účastníky soutěže. Toto minimum ovlivňuje pouze roční pořadí."
        ),
    )
    updated_at = models.DateTimeField("upraveno", auto_now=True)

    class Meta:
        verbose_name = "nastavení soutěže"
        verbose_name_plural = "nastavení soutěže"

    def clean(self):
        super().clean()
        if self.start_year and self.start_year > timezone.localdate().year:
            raise ValidationError(
                {"start_year": "Počáteční rok nesmí být v budoucnosti."}
            )

    def __str__(self):
        return f"Soutěž od roku {self.start_year}"


class OrisSyncJob(models.Model):
    class Source(models.TextChoices):
        MANUAL = "manual", "Ruční"
        SCHEDULED = "scheduled", "Automatická"

    class Status(models.TextChoices):
        QUEUED = "queued", "Ve frontě"
        RUNNING = "running", "Probíhá"
        SUCCEEDED = "succeeded", "Dokončeno"
        PARTIAL = "partial", "Dokončeno s chybami"
        FAILED = "failed", "Selhalo"

    source = models.CharField("spuštění", max_length=12, choices=Source.choices)
    scheduled_for = models.DateField(
        "plánovaný den", null=True, blank=True, unique=True
    )
    date_from = models.DateField("od data")
    date_to = models.DateField("do data")
    player = models.ForeignKey(
        Player,
        verbose_name="kládič",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="oris_sync_jobs",
    )
    status = models.CharField(
        "stav", max_length=12, choices=Status.choices, default=Status.QUEUED
    )
    active_scope = models.CharField(
        max_length=24, default="oris-ingestion", editable=False
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="spustil",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="oris_sync_jobs",
    )
    celery_task_id = models.CharField("ID úlohy", max_length=100, blank=True)
    progress_message = models.CharField("průběh", max_length=250, blank=True)
    counters = models.JSONField("souhrn", default=dict, blank=True)
    error_summary = models.TextField("chyby", blank=True)
    created_at = models.DateTimeField("vytvořeno", auto_now_add=True)
    started_at = models.DateTimeField("zahájeno", null=True, blank=True)
    finished_at = models.DateTimeField("dokončeno", null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["active_scope"],
                condition=Q(status__in=["queued", "running"]),
                name="one_active_oris_sync_job",
            )
        ]
        verbose_name = "synchronizace ORIS"
        verbose_name_plural = "synchronizace ORIS"

    def __str__(self):
        return f"{self.date_from}–{self.date_to} ({self.get_status_display()})"
