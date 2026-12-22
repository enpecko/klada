from django.contrib import admin
from django.db.models import Prefetch
from django.urls import path, reverse

from .models import Category, Event, KladaAward, Player, Result
from .result_sync import recalculate_event_awards


@admin.register(Player)
class PlayerAdmin(admin.ModelAdmin):
    change_form_template = "admin/klada/player/change_form.html"
    change_list_template = "admin/klada/player/change_list.html"

    class Media:
        js = ("klada/player_oris_lookup.js",)

    list_display = (
        "registration_number",
        "last_name",
        "first_name",
        "nickname",
        "oris_id",
        "is_active",
    )
    list_filter = ("is_active",)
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
                "oris-lookup/",
                self.admin_site.admin_view(self.oris_lookup),
                name="klada_player_oris_lookup",
            )
        ]
        return custom_urls + urls

    def oris_lookup(self, request):
        from .views import lookup_player_in_oris

        return lookup_player_in_oris(request)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        context = extra_context or {}
        context["oris_lookup_url"] = reverse("admin:klada_player_oris_lookup")
        return super().changeform_view(request, object_id, form_url, context)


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
