from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError

from klada.models import Event
from klada.oris_client import OrisApiError, get_event_discipline, get_event_list
from klada.result_sync import is_excluded_event, recalculate_event_awards, sync_event_results


def _is_ob_event(event_data):
    sport = event_data.get("Sport")
    return isinstance(sport, dict) and str(sport.get("ID")) == "1"


class Command(BaseCommand):
    help = "Importuje výsledky ORIS OB a přepočítá klády po týdnech."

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
        parser.add_argument(
            "--disciplines-only",
            action="store_true",
            help="Aktualizuje disciplíny závodů a klády bez stahování výsledků.",
        )

    def handle(self, *args, **options):
        date_from = options["datefrom"]
        date_to = options["dateto"]
        if date_from > date_to:
            raise CommandError("--datefrom musí být před --dateto nebo stejné.")

        totals = {
            "events_synced": 0,
            "events_checked": 0,
            "events_excluded": 0,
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
        }
        seen_event_ids = set()

        week_from = date_from
        while week_from <= date_to:
            week_to = min(week_from + timedelta(days=6), date_to)
            self.stdout.write(
                f"Hledám OB závody {week_from.isoformat()} až {week_to.isoformat()}…"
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

            for listed_event in listed_events:
                if not _is_ob_event(listed_event):
                    continue
                try:
                    oris_id = int(listed_event.get("ID"))
                except (TypeError, ValueError):
                    totals["failed_events"] += 1
                    continue
                if oris_id in seen_event_ids:
                    continue
                seen_event_ids.add(oris_id)

                event = Event.objects.filter(oris_id=oris_id).first()
                if event is None:
                    totals["events_missing_locally"] += 1
                    continue

                discipline_id, discipline_name = get_event_discipline(listed_event)
                if discipline_id is not None:
                    changed = (
                        event.oris_discipline_id != discipline_id
                        or event.discipline_name != discipline_name
                    )
                    if changed:
                        event.oris_discipline_id = discipline_id
                        event.discipline_name = discipline_name
                        event.save(
                            update_fields=[
                                "oris_discipline_id",
                                "discipline_name",
                                "updated_at",
                            ]
                        )

                if options["disciplines_only"]:
                    totals["events_checked"] += 1
                    award_totals = recalculate_event_awards(event)
                    totals["awards_created"] += award_totals["awards_created"]
                    totals["awards_deleted"] += award_totals["awards_deleted"]
                    if is_excluded_event(event):
                        totals["events_excluded"] += 1
                    continue

                try:
                    event_totals = sync_event_results(event)
                except OrisApiError as exc:
                    totals["failed_events"] += 1
                    self.stderr.write(
                        self.style.WARNING(f"  Závod {oris_id} přeskočen: {exc}")
                    )
                    continue

                for key, value in event_totals.items():
                    totals[key] += value
                if event_totals["events_excluded"]:
                    self.stdout.write(f"  Přeskočeno podle disciplíny: {event}")
                else:
                    totals["events_synced"] += 1
                    self.stdout.write(f"  Výsledky zpracovány: {event}")

            week_from = week_to + timedelta(days=1)

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("Souhrn synchronizace výsledků:"))
        for key, value in totals.items():
            self.stdout.write(f"  {key.replace('_', ' ')}: {value}")

