from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone

from klada.event_rules import is_excluded_oris_event_data
from klada.models import Category, Event
from klada.oris_client import (
    OrisApiError,
    get_event,
    get_event_categories,
    get_event_discipline,
    get_event_list,
    get_user_event_entries,
)
from klada.result_sync import (
    is_excluded_event,
    recalculate_event_awards,
    sync_event_results,
)


def _positive_id(value, label):
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"neplatné ORIS ID ({label})") from exc
    if parsed <= 0:
        raise ValueError(f"neplatné ORIS ID ({label})")
    return parsed


def _event_date(value):
    if not value:
        return None
    return date.fromisoformat(value)


def _is_ob_event(event_data):
    sport = event_data.get("Sport")
    return isinstance(sport, dict) and str(sport.get("ID")) == "1"


def _validate_date_range(date_from, date_to):
    if date_from > date_to:
        raise ValueError("Začátek období musí být před koncem nebo stejný.")


def _emit(progress, message):
    if progress is not None:
        progress(message)


def _weekly_event_batches(date_from, date_to, progress=None):
    _validate_date_range(date_from, date_to)
    week_from = date_from
    while week_from <= date_to:
        week_to = min(week_from + timedelta(days=6), date_to)
        _emit(
            progress,
            f"Hledám OB závody {week_from.isoformat()} až {week_to.isoformat()}…",
        )
        try:
            events = get_event_list(week_from, week_to)
        except OrisApiError as exc:
            yield {
                "date_from": week_from,
                "date_to": week_to,
                "events": None,
                "error": str(exc),
            }
        else:
            yield {
                "date_from": week_from,
                "date_to": week_to,
                "events": events,
                "error": "",
            }
        week_from = week_to + timedelta(days=1)


def _event_batches(date_from, date_to, event_batches, progress=None):
    if event_batches is not None:
        return event_batches
    return list(_weekly_event_batches(date_from, date_to, progress=progress))


def _event_totals():
    return {
        "events_created": 0,
        "events_updated": 0,
        "events_unchanged": 0,
        "categories_created": 0,
        "categories_updated": 0,
        "categories_unchanged": 0,
        "skipped_events": 0,
        "non_ob_ignored": 0,
        "excluded_disciplines_ignored": 0,
        "failed_weeks": 0,
        "error_details": [],
    }


def _result_totals():
    return {
        "events_synced": 0,
        "events_checked": 0,
        "events_excluded": 0,
        "events_future_skipped": 0,
        "events_missing_locally": 0,
        "failed_events": 0,
        "failed_weeks": 0,
        "results_created": 0,
        "results_updated": 0,
        "results_unchanged": 0,
        "results_deleted": 0,
        "results_ignored": 0,
        "awards_created": 0,
        "awards_deleted": 0,
        "error_details": [],
    }


def _add_error(totals, message):
    if len(totals["error_details"]) < 50:
        totals["error_details"].append(str(message)[:500])


def _import_event(listed_event, totals):
    if is_excluded_oris_event_data(listed_event):
        totals["excluded_disciplines_ignored"] += 1
        return

    oris_id = _positive_id(listed_event.get("ID"), "závod")
    details = get_event(oris_id)
    detail_id = _positive_id(details.get("ID"), "detail závodu")
    if detail_id != oris_id:
        raise ValueError("ID detailu závodu neodpovídá seznamu")
    if not _is_ob_event(details):
        raise ValueError("ORIS detail závodu není sport OB")

    name = (details.get("Name") or listed_event.get("Name") or "").strip()
    if not name:
        raise ValueError("chybí název závodu")
    event_date = _event_date(details.get("Date") or listed_event.get("Date"))
    discipline_id, discipline_name = get_event_discipline(listed_event)
    if discipline_id is None:
        discipline_id, discipline_name = get_event_discipline(details)

    categories = []
    for category_data in get_event_categories(details):
        class_id = _positive_id(category_data.get("ID"), "kategorie")
        category_name = (category_data.get("Name") or "").strip()
        if not category_name:
            raise ValueError(f"u kategorie {class_id} chybí název")
        categories.append((class_id, category_name))

    with transaction.atomic():
        event, created = Event.objects.get_or_create(
            oris_id=oris_id,
            defaults={
                "name": name,
                "event_date": event_date,
                "oris_discipline_id": discipline_id,
                "discipline_name": discipline_name,
            },
        )
        if created:
            totals["events_created"] += 1
        else:
            changed = (
                event.name != name
                or event.event_date != event_date
                or (discipline_id is not None and event.oris_discipline_id != discipline_id)
                or (discipline_name and event.discipline_name != discipline_name)
            )
            if changed:
                event.name = name
                event.event_date = event_date
                if discipline_id is not None:
                    event.oris_discipline_id = discipline_id
                if discipline_name:
                    event.discipline_name = discipline_name
                event.save(
                    update_fields=[
                        "name",
                        "event_date",
                        "oris_discipline_id",
                        "discipline_name",
                        "updated_at",
                    ]
                )
                totals["events_updated"] += 1
            else:
                totals["events_unchanged"] += 1

        for class_id, category_name in categories:
            category, category_created = Category.objects.get_or_create(
                event=event,
                oris_class_id=class_id,
                defaults={"name": category_name},
            )
            if category_created:
                totals["categories_created"] += 1
            elif category.name != category_name:
                category.name = category_name
                category.save(update_fields=["name"])
                totals["categories_updated"] += 1
            else:
                totals["categories_unchanged"] += 1

    return event


def import_oris_events(date_from, date_to, *, event_batches=None, progress=None):
    """Import eligible ORIS event details and categories for a date range."""
    _validate_date_range(date_from, date_to)
    totals = _event_totals()
    batches = _event_batches(date_from, date_to, event_batches, progress=progress)

    for batch in batches:
        if batch["events"] is None:
            totals["failed_weeks"] += 1
            message = (
                f"Týden {batch['date_from']} až {batch['date_to']} přeskočen: "
                f"{batch['error']}"
            )
            _add_error(totals, message)
            _emit(progress, message)
            continue

        for listed_event in batch["events"]:
            if not _is_ob_event(listed_event):
                totals["non_ob_ignored"] += 1
                continue
            if is_excluded_oris_event_data(listed_event):
                totals["excluded_disciplines_ignored"] += 1
                continue
            try:
                event = _import_event(listed_event, totals)
            except (OrisApiError, ValueError, TypeError) as exc:
                totals["skipped_events"] += 1
                message = f"Přeskočen závod {listed_event.get('ID', '?')}: {exc}"
                _add_error(totals, message)
                _emit(progress, message)
            else:
                _emit(progress, f"Importován závod {event.oris_id}: {event.name}")

    return totals


def sync_oris_results(
    date_from,
    date_to,
    *,
    disciplines_only=False,
    event_batches=None,
    progress=None,
):
    """Refresh tracked-player results and award calculations for a date range."""
    _validate_date_range(date_from, date_to)
    totals = _result_totals()
    batches = _event_batches(date_from, date_to, event_batches, progress=progress)
    seen_event_ids = set()

    for batch in batches:
        if batch["events"] is None:
            totals["failed_weeks"] += 1
            message = (
                f"Týden {batch['date_from']} až {batch['date_to']} přeskočen: "
                f"{batch['error']}"
            )
            _add_error(totals, message)
            _emit(progress, message)
            continue

        for listed_event in batch["events"]:
            if not _is_ob_event(listed_event):
                continue
            try:
                oris_id = int(listed_event.get("ID"))
            except (TypeError, ValueError):
                totals["failed_events"] += 1
                _add_error(totals, "Přeskočen závod s neplatným ORIS ID.")
                continue
            if oris_id in seen_event_ids:
                continue
            seen_event_ids.add(oris_id)

            event = Event.objects.filter(oris_id=oris_id).first()
            if event is None:
                totals["events_missing_locally"] += 1
                continue

            discipline_id, discipline_name = get_event_discipline(listed_event)
            if discipline_id is not None and (
                event.oris_discipline_id != discipline_id
                or event.discipline_name != discipline_name
            ):
                event.oris_discipline_id = discipline_id
                event.discipline_name = discipline_name
                event.save(
                    update_fields=[
                        "oris_discipline_id",
                        "discipline_name",
                        "updated_at",
                    ]
                )

            if disciplines_only:
                totals["events_checked"] += 1
                award_totals = recalculate_event_awards(event)
                totals["awards_created"] += award_totals["awards_created"]
                totals["awards_deleted"] += award_totals["awards_deleted"]
                if is_excluded_event(event):
                    totals["events_excluded"] += 1
                continue

            if is_excluded_event(event):
                event_totals = sync_event_results(event)
            elif event.event_date is not None and event.event_date > timezone.localdate():
                totals["events_future_skipped"] += 1
                continue
            else:
                try:
                    event_totals = sync_event_results(event)
                except OrisApiError as exc:
                    totals["failed_events"] += 1
                    message = f"Závod {oris_id} přeskočen: {exc}"
                    _add_error(totals, message)
                    _emit(progress, message)
                    continue

            for key, value in event_totals.items():
                totals[key] += value
            if event_totals["events_excluded"]:
                _emit(progress, f"Přeskočeno podle disciplíny: {event}")
            else:
                totals["events_synced"] += 1
                _emit(progress, f"Výsledky zpracovány: {event}")

    return totals


def _entry_event_id(entry):
    for key in (
        "EventID",
        "eventid",
        "eventId",
        "event_id",
        "CompID",
        "compid",
        "competitionID",
        "CompetitionID",
        "Comp",
        "Event",
        "Competition",
    ):
        value = entry.get(key)
        if isinstance(value, dict):
            value = value.get("ID") or value.get("id")
        try:
            event_id = int(value)
        except (TypeError, ValueError):
            continue
        if event_id > 0:
            return event_id
    for key in (
        "ID",
        "_oris_collection_key",
    ):
        value = entry.get(key)
        try:
            event_id = int(value)
        except (TypeError, ValueError):
            continue
        if event_id > 0:
            return event_id
    return None


def sync_player_oris_results(player, date_from, date_to, *, progress=None):
    """Sync results for events listed in ORIS entries for one player.

    ORIS returns full event result sets, so each successful event snapshot is
    reconciled normally. Klády are recalculated once per successfully processed
    event after all result snapshots have been loaded.
    """
    _validate_date_range(date_from, date_to)
    totals = _result_totals()
    _emit(
        progress,
        f"Hledám přihlášky kladiče {player} v období "
        f"{date_from.isoformat()} až {date_to.isoformat()}…",
    )
    entries = get_user_event_entries(player.oris_id, date_from, date_to)
    event_ids = set()
    for entry in entries:
        event_id = _entry_event_id(entry)
        if event_id is None:
            totals["failed_events"] += 1
            _add_error(totals, "Přihláška z ORISu neobsahuje platné ID závodu.")
            continue
        event_ids.add(event_id)

    events = list(
        Event.objects.filter(oris_id__in=event_ids).order_by("event_date", "oris_id")
    )
    events_by_id = {event.oris_id: event for event in events}
    missing_event_ids = sorted(event_ids - events_by_id.keys())
    totals["events_missing_locally"] = len(missing_event_ids)
    totals["failed_events"] += totals["events_missing_locally"]
    if totals["events_missing_locally"]:
        _add_error(
            totals,
            f"{totals['events_missing_locally']} závodů z přihlášek není v aplikaci uložených; "
            "nejprve naimportujte závody pro zvolené období. ORIS ID: "
            + ", ".join(str(event_id) for event_id in missing_event_ids),
        )

    affected_events = []
    for event_id in sorted(event_ids):
        event = events_by_id.get(event_id)
        if event is None:
            continue
        if event.event_date and not date_from <= event.event_date <= date_to:
            continue
        if event.event_date and event.event_date > timezone.localdate():
            totals["events_future_skipped"] += 1
            continue

        totals["events_checked"] += 1
        try:
            event_totals = sync_event_results(
                event,
                player=player,
                recalculate_awards=False,
            )
        except OrisApiError as exc:
            totals["failed_events"] += 1
            message = f"Závod {event_id} přeskočen: {exc}"
            _add_error(totals, message)
            _emit(progress, message)
            continue

        affected_events.append(event)
        for key, value in event_totals.items():
            totals[key] += value
        if event_totals["events_excluded"]:
            _emit(progress, f"Závod {event_id} je vyřazen z Klády.")
        else:
            totals["events_synced"] += 1
            _emit(progress, f"Výsledky zpracovány: {event}")

    _emit(progress, f"Přepočítávám klády v {len(affected_events)} závodech…")
    for event in affected_events:
        award_totals = recalculate_event_awards(event)
        totals["awards_created"] += award_totals["awards_created"]
        totals["awards_deleted"] += award_totals["awards_deleted"]
    return totals


def run_oris_ingestion(date_from, date_to, *, progress=None):
    """Import event details and then sync results using one weekly event listing."""
    _validate_date_range(date_from, date_to)
    batches = list(_weekly_event_batches(date_from, date_to, progress=progress))
    event_totals = import_oris_events(
        date_from,
        date_to,
        event_batches=batches,
        progress=progress,
    )
    result_totals = sync_oris_results(
        date_from,
        date_to,
        event_batches=batches,
        progress=progress,
    )
    return {"event_import": event_totals, "result_sync": result_totals}


def ingestion_has_errors(totals):
    return any(
        section.get(counter, 0)
        for section in totals.values()
        for counter in ("failed_weeks", "failed_events", "skipped_events")
    )
