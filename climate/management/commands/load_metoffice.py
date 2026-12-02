"""
Download Met Office regional climate series and store them in the database.

Examples:
    python manage.py load_metoffice --all
    python manage.py load_metoffice --region UK --parameter Tmax
    python manage.py load_metoffice --region Scotland Wales --parameter Rainfall Sunshine
    python manage.py load_metoffice --all --if-empty      # only when the DB has no data
    python manage.py load_metoffice --all --only-missing  # only datasets not loaded yet (retries failures)
    python manage.py load_metoffice --all --from-dir ./data   # offline, from local files
"""
import time

from django.core.management.base import BaseCommand, CommandError

from climate.models import ClimateRecord, Parameter, Region
from climate.services.loader import load_from_directory, load_many


class Command(BaseCommand):
    help = "Download Met Office UK and regional climate series into the database."

    def add_arguments(self, parser):
        parser.add_argument("--all", action="store_true", help="Load every region and parameter")
        parser.add_argument("--region", nargs="+", default=[], help="Region slug(s), e.g. UK Scotland")
        parser.add_argument("--parameter", nargs="+", default=[], help="Parameter code(s), e.g. Tmax Rainfall")
        parser.add_argument("--if-empty", action="store_true", help="Skip if data already exists")
        parser.add_argument("--only-missing", action="store_true",
                            help="Load only region/parameter combinations that have no data yet")
        parser.add_argument("--from-dir", help="Load from local files named {Parameter}_{Region}.txt")
        parser.add_argument("--workers", type=int, default=6, help="Parallel downloads (default 6)")

    def handle(self, *args, **options):
        if options["if_empty"] and ClimateRecord.objects.exists():
            self.stdout.write("Data already present; skipping load (--if-empty).")
            return

        if not (options["all"] or options["region"] or options["parameter"]):
            raise CommandError("Choose --all, or at least one --region / --parameter.")

        regions = Region.objects.all()
        parameters = Parameter.objects.all()
        if options["region"]:
            regions = regions.filter(slug__in=options["region"])
            missing = set(options["region"]) - set(regions.values_list("slug", flat=True))
            if missing:
                raise CommandError(f"Unknown region(s): {', '.join(sorted(missing))}")
        if options["parameter"]:
            parameters = parameters.filter(code__in=options["parameter"])
            missing = set(options["parameter"]) - set(parameters.values_list("code", flat=True))
            if missing:
                raise CommandError(f"Unknown parameter(s): {', '.join(sorted(missing))}")

        regions, parameters = list(regions), list(parameters)
        pairs = [(r, p) for r in regions for p in parameters]
        if options["only_missing"]:
            loaded = set(ClimateRecord.objects.values_list("region_id", "parameter_id").distinct())
            pairs = [(r, p) for r, p in pairs if (r.id, p.id) not in loaded]
            if not pairs:
                self.stdout.write("All requested datasets are already loaded.")
                return
        self.stdout.write(f"Loading {len(pairs)} dataset(s)...")
        started = time.monotonic()

        def report(result):
            if result.ok:
                self.stdout.write(self.style.SUCCESS(
                    f"  OK    {result.region:<26} {result.parameter:<12} {result.rows} values"))
            else:
                self.stdout.write(self.style.ERROR(
                    f"  FAIL  {result.region:<26} {result.parameter:<12} {result.message[:80]}"))

        if options["from_dir"]:
            results = load_from_directory(options["from_dir"], regions, parameters, on_result=report, pairs=pairs)
        else:
            results = load_many(regions, parameters, workers=options["workers"], on_result=report, pairs=pairs)

        ok = sum(r.ok for r in results)
        rows = sum(r.rows for r in results)
        self.stdout.write(
            f"Finished in {time.monotonic() - started:.1f}s: {ok}/{len(results)} datasets, {rows} values stored."
        )
        if results and ok == 0:
            raise CommandError("Every dataset failed. Check your internet connection and the logs above.")
