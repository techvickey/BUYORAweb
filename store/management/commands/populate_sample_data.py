from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Sample data seeder (Disabled: Store is running with 100% real user catalog data)'

    def handle(self, *args, **kwargs):
        self.stdout.write(
            self.style.WARNING(
                "Demo data population is disabled. BUYORA is ready for real products, categories, sellers, and orders."
            )
        )
