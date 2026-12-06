from django.core.management.base import BaseCommand

from clinic.demo import seed_demo


class Command(BaseCommand):
    help = "Replace all clinic data (services, dentists, patients, appointments) with fresh demo data."

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, default=2026, help="Random seed for repeatable data.")

    def handle(self, *args, **options):
        stats = seed_demo(seed=options["seed"])
        summary = ", ".join(f"{count} {name}" for name, count in stats.items())
        self.stdout.write(self.style.SUCCESS(f"Demo data loaded: {summary}."))
        self.stdout.write("Demo login: username 'demo', password 'demo12345'.")
