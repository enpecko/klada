from datetime import date

from django.core.management.base import BaseCommand, CommandError

from klada.services.oris_ingestion import import_oris_events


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
        try:
            totals = import_oris_events(
                options["datefrom"],
                options["dateto"],
                progress=self.stdout.write,
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("Souhrn importu:"))
        for key, value in totals.items():
            if key != "error_details":
                self.stdout.write(f"  {key.replace('_', ' ')}: {value}")
