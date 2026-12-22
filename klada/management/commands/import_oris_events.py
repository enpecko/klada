from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from klada.event_rules import is_excluded_oris_event_data
from klada.models import Category, Event
from klada.oris_client import (
    OrisApiError,
    get_event,
    get_event_categories,
    get_event_discipline,
    get_event_list,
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


class Command(BaseCommand):
    help = "Importuje OB závody po týdnech; vyloučené ORIS disciplíny přeskočí."

    def add_arguments(self, parser):
        parser.add_argument(
            "--datefrom",
            required=True,
            type=date.fromisoformat,
            help="Začátek období ve formátu RRRR-MM-DD.",
        )
        parser.add_argument(
            "--dateto",
            required=True,
            type=date.fromisoformat,
            help="Konec období ve formátu RRRR-MM-DD.",
        )

    def handle(self, *args, **options):
        date_from = options["datefrom"]
        date_to = options["dateto"]
        if date_from > date_to:
            raise CommandError("--datefrom musí být před --dateto nebo stejné.")

        totals = {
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
        }

        week_from = date_from
        while week_from <= date_to:
            week_to = min(week_from + timedelta(days=6), date_to)
            self.stdout.write(
                f"Načítám závody {week_from.isoformat()} až {week_to.isoformat()}…"
            )
            try:
                listed_events = get_event_list(week_from, week_to)
            except OrisApiError as exc:
                totals["failed_weeks"] += 1
                self.stderr.write(
                    self.style.WARNING(
                        f"  Týden {week_from} až {week_to} přeskočen: {exc}"
                    )
                )
                week_from = week_to + timedelta(days=1)
                continue

            self.stdout.write(f"  Nalezeno závodů: {len(listed_events)}")
            for listed_event in listed_events:
                if not _is_ob_event(listed_event):
                    totals["non_ob_ignored"] += 1
                    continue
                if is_excluded_oris_event_data(listed_event):
                    totals["excluded_disciplines_ignored"] += 1
                    continue
                try:
                    self._import_event(listed_event, totals)
                except (OrisApiError, ValueError, TypeError) as exc:
                    totals["skipped_events"] += 1
                    self.stderr.write(
                        self.style.WARNING(f"  Přeskočen závod: {exc}")
                    )

            week_from = week_to + timedelta(days=1)

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("Souhrn importu:"))
        for key, value in totals.items():
            self.stdout.write(f"  {key.replace('_', ' ')}: {value}")

    def _import_event(self, listed_event, totals):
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

        self.stdout.write(f"    Importován závod {oris_id}: {name}")
