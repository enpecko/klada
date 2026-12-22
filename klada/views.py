import json
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.db.models import Prefetch
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import (
    Category,
    CompetitionEntry,
    CompetitionSettings,
    Event,
    KladaAward,
    Player,
    Result,
)
from .result_sync import category_has_klada_opportunity, is_excluded_event


ORIS_API_URL = "https://oris.ceskyorientak.cz/API/"


def _player_display_name(player):
    full_name = " ".join(part for part in (player.first_name, player.last_name) if part)
    if player.nickname and full_name:
        return f"{player.nickname} ({full_name})"
    return player.nickname or full_name or player.registration_number


def _format_elapsed_seconds(seconds):
    if seconds is None:
        return "—"
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def _eligible_started_results(year=None):
    result_query = Result.objects.filter(started=True)
    competition_settings = CompetitionSettings.objects.first()
    if competition_settings:
        result_query = result_query.filter(
            category__event__event_date__year__gte=competition_settings.start_year
        )
    if year is not None:
        competition_player_ids = CompetitionEntry.objects.filter(
            year=year, in_competition=True
        ).values_list("player_id", flat=True)
        result_query = result_query.filter(
            category__event__event_date__year=year,
            player_id__in=competition_player_ids,
        )
        results = list(result_query.select_related("category__event"))
    else:
        competition_memberships = set(
            CompetitionEntry.objects.filter(in_competition=True).values_list(
                "player_id", "year"
            )
        )
        results = [
            result
            for result in result_query.select_related("category__event")
            if result.category.event.event_date is not None
            and (result.player_id, result.category.event.event_date.year)
            in competition_memberships
        ]
    category_starters = Counter()
    for result in results:
        if not is_excluded_event(result.category.event):
            category_starters[result.category_id] += 1

    eligible_category_ids = {
        category_id
        for category_id, started_count in category_starters.items()
        if category_has_klada_opportunity(started_count)
    }
    eligible_results = [
        result for result in results if result.category_id in eligible_category_ids
    ]
    return eligible_results, eligible_category_ids


def _available_competition_years():
    current_year = timezone.localdate().year
    eligible_results, _ = _eligible_started_results()
    scored_years = {
        result.category.event.event_date.year
        for result in eligible_results
        if result.category.event.event_date is not None
    }
    return sorted(scored_years | {current_year}, reverse=True)


def _selected_competition_year(request, available_years):
    current_year = timezone.localdate().year
    raw_year = request.GET.get("year", "")
    try:
        requested_year = int(raw_year)
    except (TypeError, ValueError):
        return current_year
    return requested_year if requested_year in available_years else current_year


def leaderboard(request):
    available_years = _available_competition_years()
    selected_year = _selected_competition_year(request, available_years)
    competition_entries = list(
        CompetitionEntry.objects.filter(
            year=selected_year, in_competition=True
        ).select_related("player")
    )
    players = [entry.player for entry in competition_entries]
    competition_settings = CompetitionSettings.objects.first()
    minimum_races_per_year = (
        competition_settings.minimum_races_per_year if competition_settings else 5
    )
    stats = {
        player.pk: {
            "player": player,
            "races": 0,
            "race_event_ids": set(),
            "kladas": 0,
            "disqualified_kladas": 0,
        }
        for player in players
    }

    eligible_results, eligible_category_ids = _eligible_started_results(selected_year)
    for result in eligible_results:
        stats[result.player_id]["race_event_ids"].add(result.category.event_id)

    awards = KladaAward.objects.filter(
        player_id__in=stats,
        category_id__in=eligible_category_ids,
    )
    for award in awards:
        stats[award.player_id]["kladas"] += 1
        if award.reason == KladaAward.Reason.DISQUALIFIED:
            stats[award.player_id]["disqualified_kladas"] += 1

    ranked = []
    not_qualified = []
    for row in stats.values():
        row["races"] = len(row.pop("race_event_ids"))
        if row["races"] >= minimum_races_per_year:
            row["index_ratio"] = Fraction(row["kladas"], row["races"])
            row["index_display"] = (
                f"{Decimal(row['kladas']) / Decimal(row['races']):.3f}".replace(
                    ".", ","
                )
            )
            ranked.append(row)
        else:
            row["index_ratio"] = None
            row["index_display"] = "—"
            not_qualified.append(row)

    not_qualified.sort(
        key=lambda row: (
            -row["races"],
            row["player"].last_name.casefold(),
            row["player"].first_name.casefold(),
            row["player"].nickname.casefold(),
        )
    )

    ranked.sort(
        key=lambda row: (
            row["index_ratio"],
            -row["races"],
            row["disqualified_kladas"],
            row["player"].last_name.casefold(),
            row["player"].first_name.casefold(),
            row["player"].nickname.casefold(),
        )
    )

    place = 0
    previous_tie_key = None
    for position, row in enumerate(ranked, start=1):
        tie_key = (
            row["index_ratio"],
            row["races"],
            row["disqualified_kladas"],
        )
        if tie_key != previous_tie_key:
            place = position
            previous_tie_key = tie_key
        row["place"] = place

    for row in not_qualified:
        row["place"] = None

    return render(
        request,
        "klada/leaderboard.html",
        {
            "leaderboard": ranked,
            "not_qualified": not_qualified,
            "available_years": available_years,
            "selected_year": selected_year,
            "current_year": timezone.localdate().year,
            "minimum_races_per_year": minimum_races_per_year,
        },
    )


def player_awards(request, player_id):
    available_years = _available_competition_years()
    selected_year = _selected_competition_year(request, available_years)
    player = get_object_or_404(Player, pk=player_id)
    _, eligible_category_ids = _eligible_started_results(selected_year)
    is_competitor = CompetitionEntry.objects.filter(
        player=player, year=selected_year, in_competition=True
    ).exists()
    all_awards = KladaAward.objects.filter(player=player).select_related("category__event")
    awards = [
        award
        for award in all_awards
        if is_competitor
        and award.category_id in eligible_category_ids
        and not is_excluded_event(award.category.event)
    ]
    awards.sort(
        key=lambda award: (
            award.category.event.event_date is not None,
            award.category.event.event_date,
            award.category.event.name.casefold(),
            award.category.name.casefold(),
            award.created_at,
        ),
        reverse=True,
    )
    return render(
        request,
        "klada/player_awards.html",
        {
            "player": player,
            "awards": awards,
            "selected_year": selected_year,
        },
    )


def event_detail(request, event_id):
    event = get_object_or_404(Event, pk=event_id)
    categories = (
        event.categories.filter(results__isnull=False)
        .order_by("name")
        .distinct()
        .prefetch_related(
            Prefetch(
                "results",
                queryset=Result.objects.select_related("player").order_by(
                    "place", "player__last_name", "player__first_name"
                ),
            )
        )
    )

    category_rows = []
    for category in categories:
        results = [
            {
                "place": result.place,
                "player": _player_display_name(result.player),
                "time": result.status_raw
                or _format_elapsed_seconds(result.elapsed_seconds),
                "started": (
                    "Ano" if result.started is True else
                    "Ne" if result.started is False else "—"
                ),
            }
            for result in category.results.all()
        ]
        category_rows.append({"category": category, "results": results})

    return render(
        request,
        "klada/event_detail.html",
        {
            "event": event,
            "category_rows": category_rows,
            "selected_year": _selected_competition_year(
                request, _available_competition_years()
            ),
        },
    )


def player_races(request, player_id):
    available_years = _available_competition_years()
    selected_year = _selected_competition_year(request, available_years)
    player = get_object_or_404(Player, pk=player_id)
    eligible_results, _ = _eligible_started_results(selected_year)
    player_category_ids = {
        result.category_id
        for result in eligible_results
        if result.player_id == player.pk
    }
    categories = (
        Category.objects.filter(pk__in=player_category_ids)
        .select_related("event")
        .order_by("-event__event_date", "event__name", "name")
        .prefetch_related(
            Prefetch(
                "results",
                queryset=Result.objects.select_related("player").order_by(
                    "place", "player__last_name", "player__first_name"
                ),
            )
        )
    )

    races_by_event = {}
    for category in categories:
        race = races_by_event.setdefault(
            category.event_id,
            {"event": category.event, "categories": []},
        )
        results = [
            {
                "place": result.place,
                "player": _player_display_name(result.player),
                "time": result.status_raw
                or _format_elapsed_seconds(result.elapsed_seconds),
                "started": (
                    "Ano" if result.started is True else
                    "Ne" if result.started is False else "—"
                ),
            }
            for result in category.results.all()
        ]
        race["categories"].append({"category": category, "results": results})

    return render(
        request,
        "klada/player_races.html",
        {
            "player": player,
            "races": list(races_by_event.values()),
            "selected_year": selected_year,
        },
    )


@require_POST
def lookup_player_in_oris(request):
    registration_number = request.POST.get("registration_number", "").strip().upper()
    if not registration_number or len(registration_number) > 20:
        return JsonResponse(
            {"error": "Zadej platné registrační číslo."}, status=400
        )

    query = urlencode(
        {"format": "json", "method": "getUser", "rgnum": registration_number}
    )
    api_request = Request(
        f"{ORIS_API_URL}?{query}",
        headers={"Accept": "application/json", "User-Agent": "KladaApp/0.1"},
    )

    try:
        with urlopen(api_request, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "ORIS se nepodařilo kontaktovat. Zkus to znovu později."},
            status=502,
        )

    if not isinstance(payload, dict) or payload.get("Status") != "OK":
        return JsonResponse(
            {"error": "ORIS osobu s tímto registračním číslem nenašel."}, status=404
        )

    person = payload.get("Data")
    if not isinstance(person, dict):
        return JsonResponse(
            {"error": "ORIS vrátil neúplné údaje o osobě."}, status=502
        )

    oris_id = person.get("ID")
    if not oris_id or not str(oris_id).isdigit():
        return JsonResponse(
            {"error": "ORIS vrátil neúplné údaje o osobě."}, status=502
        )

    return JsonResponse(
        {
            "registration_number": registration_number,
            "oris_id": str(oris_id),
            "first_name": person.get("FirstName") or "",
            "last_name": person.get("LastName") or "",
        }
    )
