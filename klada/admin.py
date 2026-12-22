from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.urls import path, reverse
from django.shortcuts import redirect
from django.template.response import TemplateResponse

from .forms import OrisSyncRequestForm, PlayerOrisResultsRequestForm
from .models import (
    Category,
    CompetitionEntry,
    CompetitionSettings,
    Event,
    KladaAward,
    OrisSyncJob,
    Player,
    Result,
)
from .oris_jobs import (
    ActiveOrisSyncJobError,
    OrisJobDispatchError,
    enqueue_oris_sync_job,
)
from .result_sync import recalculate_event_awards


class CompetitionEntryInline(admin.TabularInline):
    model = CompetitionEntry
    extra = 0
    fields = ("year", "in_competition")
    ordering = ("-year",)
    verbose_name = "roční účast v soutěži"
    verbose_name_plural = "Zařazení do soutěže podle roku"


@admin.register(Player)
class PlayerAdmin(admin.ModelAdmin):
    change_form_template = "admin/klada/player/change_form.html"
    change_list_template = "admin/klada/player/change_list.html"
    inlines = (CompetitionEntryInline,)

    class Media:
        js = ("klada/player_oris_lookup.js",)

    list_display = (
        "registration_number",
        "last_name",
        "first_name",
        "nickname",
        "oris_id",
    )
    search_fields = (
        "registration_number",
        "oris_id",
        "first_name",
        "last_name",
        "nickname",
    )
    ordering = ("last_name", "first_name")

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "sync-results/<path:object_id>/",
                self.admin_site.admin_view(self.sync_results_view),
                name="klada_player_sync_results",
            ),
            path(
                "oris-lookup/",
                self.admin_site.admin_view(self.oris_lookup),
                name="klada_player_oris_lookup",
            )
        ]
        return custom_urls + urls

    def sync_results_view(self, request, object_id):
        from django.http import Http404

        player = self.get_object(request, object_id)
        if player is None:
            raise Http404
        if not self.has_change_permission(request, player):
            raise PermissionDenied

        form = PlayerOrisResultsRequestForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            try:
                job = enqueue_oris_sync_job(
                    form.cleaned_data["date_from"],
                    form.cleaned_data["date_to"],
                    source=OrisSyncJob.Source.MANUAL,
                    requested_by=request.user,
                    player=player,
                )
            except ActiveOrisSyncJobError as exc:
                messages.warning(
                    request,
                    f"Synchronizace {exc.job.pk} už je {exc.job.get_status_display().lower()}.",
                )
                return redirect("admin:klada_orissyncjob_changelist")
            except OrisJobDispatchError:
                messages.error(
                    request,
                    "Úlohu se nepodařilo zařadit do fronty. Podrobnosti jsou v přehledu synchronizací.",
                )
                return redirect("admin:klada_orissyncjob_changelist")

            if job is not None:
                messages.success(
                    request,
                    f"Načtení výsledků pro {player} bylo zařazeno do fronty.",
                )
            return redirect("admin:klada_orissyncjob_changelist")

        context = {
            **self.admin_site.each_context(request),
            "title": f"Načíst výsledky z ORISu: {player}",
            "form": form,
            "player": player,
            "opts": self.model._meta,
        }
        return TemplateResponse(
            request,
            "admin/klada/player/run_sync.html",
            context,
        )

    def oris_lookup(self, request):
        from .views import lookup_player_in_oris

        return lookup_player_in_oris(request)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        context = extra_context or {}
        context["oris_lookup_url"] = reverse("admin:klada_player_oris_lookup")
        if object_id:
            context["player_sync_url"] = reverse(
                "admin:klada_player_sync_results", args=[object_id]
            )
        return super().changeform_view(request, object_id, form_url, context)

    def save_related(self, request, form, formsets, change):
        player = form.instance
        before = dict(
            CompetitionEntry.objects.filter(player=player).values_list(
                "year", "in_competition"
            )
        )
        super().save_related(request, form, formsets, change)
        after = dict(
            CompetitionEntry.objects.filter(player=player).values_list(
                "year", "in_competition"
            )
        )
        changed_years = {
            year
            for year in before.keys() | after.keys()
            if before.get(year) != after.get(year)
        }
        if not changed_years:
            return

        affected_events = Event.objects.filter(
            event_date__year__in=changed_years,
            categories__results__player=player,
        ).distinct()
        recalculated_events = 0
        for event in affected_events:
            recalculate_event_awards(event)
            recalculated_events += 1
        if recalculated_events:
            messages.success(
                request,
                f"Zařazení do soutěže uloženo. Přepočítány klády "
                f"v {recalculated_events} závodech.",
            )


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    change_form_template = "admin/klada/event/change_form.html"
    list_display = (
        "event_date",
        "name",
        "discipline_name",
        "exclude_from_klada",
        "oris_id",
    )
    list_filter = ("event_date", "oris_discipline_id", "exclude_from_klada")
    search_fields = ("name", "oris_id", "discipline_name")
    fieldsets = (
        (
            None,
            {
                "fields": (
                    "name",
                    "event_date",
                    "oris_id",
                    "discipline_name",
                    "oris_discipline_id",
                    "exclude_from_klada",
                )
            },
        ),
    )

    def save_model(self, request, obj, form, change):
        exclusion_changed = change and "exclude_from_klada" in form.changed_data
        super().save_model(request, obj, form, change)
        if exclusion_changed:
            recalculate_event_awards(obj)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        context = extra_context or {}
        event = self.get_object(request, object_id) if object_id else None
        if event is not None:
            category_rows = []
            categories = event.categories.order_by("name").prefetch_related(
                Prefetch(
                    "results",
                    queryset=Result.objects.select_related("player").order_by(
                        "place", "player__last_name", "player__first_name"
                    ),
                )
            )
            for category in categories:
                rows = []
                for result in category.results.all():
                    player = result.player
                    full_name = " ".join(
                        part for part in (player.first_name, player.last_name) if part
                    )
                    player_label = player.nickname or full_name or player.registration_number
                    if player.nickname and full_name:
                        player_label = f"{player.nickname} ({full_name})"

                    elapsed = result.elapsed_seconds
                    if elapsed is None:
                        time_label = result.status_raw or "—"
                    else:
                        minutes, seconds = divmod(elapsed, 60)
                        hours, minutes = divmod(minutes, 60)
                        time_label = (
                            f"{hours}:{minutes:02}:{seconds:02}"
                            if hours
                            else f"{minutes}:{seconds:02}"
                        )

                    if result.started is True:
                        started_label = "Ano"
                    elif result.started is False:
                        started_label = "Ne"
                    else:
                        started_label = "—"
                    rows.append(
                        {
                            "place": result.place,
                            "player": player_label,
                            "time": time_label,
                            "started": started_label,
                        }
                    )
                category_rows.append({"category": category, "results": rows})
            context["event_result_categories"] = category_rows
        return super().changeform_view(request, object_id, form_url, context)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "event", "oris_class_id")
    list_filter = ("event__event_date",)
    search_fields = ("name", "event__name", "oris_class_id")


@admin.register(Result)
class ResultAdmin(admin.ModelAdmin):
    list_display = (
        "player",
        "category",
        "started",
        "status_raw",
        "elapsed_seconds",
        "place",
    )
    list_filter = ("started", "status_raw", "category__event__event_date")
    search_fields = ("player__registration_number", "player__last_name", "category__name")


@admin.register(KladaAward)
class KladaAwardAdmin(admin.ModelAdmin):
    list_display = ("player", "category", "reason", "created_at")
    list_filter = ("reason", "category__event__event_date")
    search_fields = ("player__registration_number", "player__last_name", "category__name")


@admin.register(CompetitionSettings)
class CompetitionSettingsAdmin(admin.ModelAdmin):
    list_display = ("start_year", "minimum_races_per_year", "updated_at")
    fields = ("start_year", "minimum_races_per_year", "updated_at")
    readonly_fields = ("updated_at",)

    def has_add_permission(self, request):
        return not CompetitionSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(OrisSyncJob)
class OrisSyncJobAdmin(admin.ModelAdmin):
    change_list_template = "admin/klada/orissyncjob/change_list.html"
    list_display = (
        "status",
        "source",
        "player",
        "date_from",
        "date_to",
        "created_at",
        "requested_by",
        "progress_message",
        "summary",
    )
    list_filter = ("status", "source")
    ordering = ("-created_at",)
    readonly_fields = (
        "source",
        "scheduled_for",
        "date_from",
        "date_to",
        "player",
        "status",
        "requested_by",
        "celery_task_id",
        "progress_message",
        "counters",
        "error_summary",
        "created_at",
        "started_at",
        "finished_at",
    )
    fieldsets = (
        (None, {"fields": ("status", "source", "player", "date_from", "date_to")}),
        (
            "Průběh",
            {
                "fields": (
                    "progress_message",
                    "counters",
                    "error_summary",
                    "requested_by",
                    "celery_task_id",
                )
            },
        ),
        ("Časy", {"fields": ("created_at", "started_at", "finished_at")}),
    )

    def get_urls(self):
        custom_urls = [
            path(
                "run-sync/",
                self.admin_site.admin_view(self.run_sync_view),
                name="klada_orissyncjob_run",
            )
        ]
        return custom_urls + super().get_urls()

    def run_sync_view(self, request):
        form = OrisSyncRequestForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            try:
                job = enqueue_oris_sync_job(
                    form.cleaned_data["date_from"],
                    form.cleaned_data["date_to"],
                    source=OrisSyncJob.Source.MANUAL,
                    requested_by=request.user,
                )
            except ActiveOrisSyncJobError as exc:
                messages.warning(
                    request,
                    f"Synchronizace {exc.job.pk} už je {exc.job.get_status_display().lower()}.",
                )
                return redirect("admin:klada_orissyncjob_changelist")
            except OrisJobDispatchError:
                messages.error(
                    request,
                    "Úlohu se nepodařilo zařadit do fronty. Podrobnosti jsou v přehledu synchronizací.",
                )
                return redirect("admin:klada_orissyncjob_changelist")

            messages.success(
                request,
                "Synchronizace byla zařazena do fronty. Její průběh uvidíte v přehledu.",
            )
            return redirect("admin:klada_orissyncjob_changelist")

        context = {
            **self.admin_site.each_context(request),
            "title": "Spustit synchronizaci ORIS",
            "form": form,
            "opts": self.model._meta,
        }
        return TemplateResponse(
            request,
            "admin/klada/orissyncjob/run_sync.html",
            context,
        )

    @admin.display(description="Souhrn")
    def summary(self, obj):
        imported = obj.counters.get("event_import", {})
        synced = obj.counters.get("result_sync", {})
        return (
            f"závody +{imported.get('events_created', 0)}, "
            f"výsledky +{synced.get('results_created', 0)} / "
            f"~{synced.get('results_updated', 0)}, "
            f"klády +{synced.get('awards_created', 0)} / "
            f"-{synced.get('awards_deleted', 0)}"
        )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.is_staff

    def has_change_permission(self, request, obj=None):
        return request.user.is_staff and request.method in {"GET", "HEAD", "OPTIONS"}
