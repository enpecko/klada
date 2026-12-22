from datetime import date

from django.core.management.base import BaseCommand, CommandError

from klada.services.oris_ingestion import sync_oris_results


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
        try:
            totals = sync_oris_results(
                options["datefrom"],
                options["dateto"],
                disciplines_only=options["disciplines_only"],
                progress=self.stdout.write,
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("Souhrn synchronizace výsledků:"))
        for key, value in totals.items():
            if key != "error_details":
                self.stdout.write(f"  {key.replace('_', ' ')}: {value}")
