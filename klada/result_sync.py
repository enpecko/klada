import re

from django.db import transaction

from .event_rules import is_excluded_oris_event_data
from .models import Category, CompetitionEntry, KladaAward, Player, Result
from .oris_client import get_event_results


_DID_NOT_FINISH = {"DNF", "NEDOKONCIL", "NEDOKONČIL"}
_DID_NOT_START = {
    "DNS",
    "NENASTOUPIL",
    "NENASTOUPILA",
    "NESTARTOVAL",
    "NESTARTOVALA",
}
MIN_ACTIVE_STARTERS_FOR_KLADA = 3
def is_excluded_event(event):
    """Whether the ORIS discipline is outside the individual Kláda competition."""
    if event.exclude_from_klada:
        return True
    discipline = (
        {"ID": event.oris_discipline_id}
        if event.oris_discipline_id is not None
        else None
    )
    return is_excluded_oris_event_data({"Discipline": discipline, "Name": event.name})


def category_has_klada_opportunity(started_player_count):
    """Whether a category has enough competition-member starters for a Kláda."""
    return started_player_count >= MIN_ACTIVE_STARTERS_FOR_KLADA


def parse_elapsed_seconds(value):
    """Parse an ORIS duration such as 40:02 or 1:02:03 into seconds."""
    if not value:
        return None
    match = re.fullmatch(r"\s*(\d+):(\d{1,2})(?::(\d{1,2}))?\s*", str(value))
    if not match:
        return None

    first, second, third = match.groups()
    if third is None:
        minutes, seconds = int(first), int(second)
        if seconds >= 60:
            return None
        return minutes * 60 + seconds

    hours, minutes, seconds = int(first), int(second), int(third)
    if minutes >= 60 or seconds >= 60:
        return None
    return hours * 3600 + minutes * 60 + seconds


def _is_disqualified(raw_status):
    return str(raw_status or "").strip().upper() in {"DISK", "DISQ", "DSQ"}


def _is_did_not_start(*raw_statuses):
    return any(
        str(raw_status or "").strip().upper() in _DID_NOT_START
        for raw_status in raw_statuses
    )


def _parse_place(value):
    match = re.match(r"^\s*(\d+)", str(value or ""))
    return int(match.group(1)) if match else None


def _map_result(raw_result):
    raw_time = str(raw_result.get("Time") or "").strip()
    raw_place = str(raw_result.get("Place") or "").strip()
    elapsed_seconds = parse_elapsed_seconds(raw_time)
    did_not_start = _is_did_not_start(raw_time, raw_place)
    disqualified = _is_disqualified(raw_time) or _is_disqualified(raw_place)

    if did_not_start:
        status_raw = "DNS"
    elif disqualified:
        status_raw = "DISK"
    else:
        status_raw = raw_time if raw_time and elapsed_seconds is None else ""
    started = False if did_not_start else bool(
        raw_result.get("StartTime")
        or raw_result.get("FinishTime")
        or elapsed_seconds is not None
        or disqualified
        or raw_time.upper() in _DID_NOT_FINISH
    )

    return {
        "started": started,
        "status_raw": status_raw[:50],
        "elapsed_seconds": None if disqualified or did_not_start else elapsed_seconds,
        "place": _parse_place(raw_place),
    }


def _player_maps():
    by_oris_id = {}
    by_registration_number = {}
    for player in Player.objects.all():
        by_oris_id[str(player.oris_id)] = player
        by_registration_number[player.registration_number.strip().upper()] = player
    return by_oris_id, by_registration_number


def recalculate_event_awards(event):
    """Reconcile every award for an event against its current tracked results."""
    created = 0
    deleted = 0

    if is_excluded_event(event):
        deleted = KladaAward.objects.filter(category__event=event).delete()[0]
        return {"awards_created": created, "awards_deleted": deleted}

    competition_player_ids = set()
    if event.event_date is not None:
        competition_player_ids = set(
            CompetitionEntry.objects.filter(
                year=event.event_date.year,
                in_competition=True,
            ).values_list("player_id", flat=True)
        )

    for category in event.categories.all():
        started = [
            result
            for result in category.results.all()
            if result.player_id in competition_player_ids and result.started is True
        ]
        expected = set()

        if category_has_klada_opportunity(len(started)):
            disqualified = [result for result in started if _is_disqualified(result.status_raw)]
            expected.update(
                (result.player_id, KladaAward.Reason.DISQUALIFIED)
                for result in disqualified
            )

            valid_times = [
                result
                for result in started
                if not _is_disqualified(result.status_raw)
                and result.elapsed_seconds is not None
            ]
            if len(valid_times) >= 3:
                slowest_time = max(result.elapsed_seconds for result in valid_times)
                expected.update(
                    (result.player_id, KladaAward.Reason.SLOWEST_TIME)
                    for result in valid_times
                    if result.elapsed_seconds == slowest_time
                )

        existing = {
            (award.player_id, award.reason): award
            for award in category.awards.all()
        }
        stale_ids = [
            award.pk
            for key, award in existing.items()
            if key not in expected
        ]
        if stale_ids:
            deleted += KladaAward.objects.filter(pk__in=stale_ids).delete()[0]

        for player_id, reason in expected:
            if (player_id, reason) not in existing:
                KladaAward.objects.create(
                    category=category,
                    player_id=player_id,
                    reason=reason,
                )
                created += 1

    return {"awards_created": created, "awards_deleted": deleted}


def sync_event_results(event, *, player=None, recalculate_awards=True):
    if is_excluded_event(event):
        award_totals = (
            recalculate_event_awards(event)
            if recalculate_awards
            else {"awards_created": 0, "awards_deleted": 0}
        )
        return {
            "events_excluded": 1,
            "results_created": 0,
            "results_updated": 0,
            "results_unchanged": 0,
            "results_deleted": 0,
            "results_ignored": 0,
            **award_totals,
        }

    raw_results = get_event_results(event.oris_id)
    return _sync_event_result_snapshot(
        event,
        raw_results,
        only_player=player,
        recalculate_awards=recalculate_awards,
    )


@transaction.atomic
def _sync_event_result_snapshot(
    event, raw_results, *, only_player=None, recalculate_awards=True
):
    """Import one complete event snapshot, optionally recalculating awards."""
    categories = {
        str(category.oris_class_id): category
        for category in event.categories.all()
    }
    by_oris_id, by_registration_number = _player_maps()
    expected_results = {}
    ignored = 0

    for raw_result in raw_results:
        category = categories.get(str(raw_result.get("ClassID") or ""))
        if category is None:
            ignored += 1
            continue

        player = None
        user_id = str(raw_result.get("UserID") or "").strip()
        if user_id:
            player = by_oris_id.get(user_id)
        if player is None:
            registration_number = str(raw_result.get("RegNo") or "").strip().upper()
            if registration_number:
                player = by_registration_number.get(registration_number)
        if player is None:
            ignored += 1
            continue
        if only_player is not None and only_player.pk != player.pk:
            ignored += 1
            continue

        expected_results[(category.pk, player.pk)] = _map_result(raw_result)

    created = 0
    updated = 0
    unchanged = 0
    deleted = 0
    categories = list(event.categories.all())
    existing_result_query = Result.objects.filter(category__event=event)
    if only_player is not None:
        existing_result_query = existing_result_query.filter(player=only_player)
    existing_results = {
        (result.category_id, result.player_id): result
        for result in existing_result_query
    }

    for key, defaults in expected_results.items():
        result = existing_results.get(key)
        if result is None:
            Result.objects.create(
                category_id=key[0],
                player_id=key[1],
                **defaults,
            )
            created += 1
            continue

        changed_fields = [
            field
            for field, value in defaults.items()
            if getattr(result, field) != value
        ]
        if changed_fields:
            for field in changed_fields:
                setattr(result, field, defaults[field])
            result.save(update_fields=[*changed_fields, "updated_at"])
            updated += 1
        else:
            unchanged += 1

    stale_keys = set(existing_results) - set(expected_results)
    if stale_keys:
        for category in categories:
            stale_player_ids = [
                player_id
                for category_id, player_id in stale_keys
                if category_id == category.pk
            ]
            if stale_player_ids:
                deleted += Result.objects.filter(
                    category=category, player_id__in=stale_player_ids
                ).delete()[0]

    award_totals = (
        recalculate_event_awards(event)
        if recalculate_awards
        else {"awards_created": 0, "awards_deleted": 0}
    )
    return {
        "events_excluded": 0,
        "results_created": created,
        "results_updated": updated,
        "results_unchanged": unchanged,
        "results_deleted": deleted,
        "results_ignored": ignored,
        **award_totals,
    }
