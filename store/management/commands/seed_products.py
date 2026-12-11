import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from store.models import Category, Product


class Command(BaseCommand):
    help = "Seed catalog products from the frontend's data/db.json (development only)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--path",
            default=None,
            help="Path to db.json. Defaults to <repo>/ecommerce/data/db.json.",
        )

    def handle(self, *args, **options):
        path = (
            Path(options["path"])
            if options["path"]
            else Path(settings.BASE_DIR).parent / "ecommerce" / "data" / "db.json"
        )
        if not path.exists():
            raise CommandError(f"File not found: {path}")

        raw = json.loads(path.read_text(encoding="utf-8"))
        products = raw.get("products", [])
        if not products:
            raise CommandError("No products found in the file.")

        # Bulk operations keep this to a handful of round trips, which matters
        # on a slow/hotspot connection to a managed database.
        with transaction.atomic():
            category_names = sorted(
                {item.get("category") or "uncategorized" for item in products}
            )
            existing_categories = {
                category.name: category
                for category in Category.objects.filter(name__in=category_names)
            }
            Category.objects.bulk_create(
                [
                    Category(name=name)
                    for name in category_names
                    if name not in existing_categories
                ],
                ignore_conflicts=True,
            )
            categories = {
                category.name: category
                for category in Category.objects.filter(name__in=category_names)
            }

            existing_ids = set(
                Product.objects.filter(
                    id__in=[item["id"] for item in products]
                ).values_list("id", flat=True)
            )

            new_products = []
            for item in products:
                if item["id"] in existing_ids:
                    continue
                new_products.append(
                    Product(
                        id=item["id"],
                        name=item.get("name", ""),
                        price=item.get("price", 0),
                        category=categories[item.get("category") or "uncategorized"],
                        defaultSize=item.get("defaultSize", "L"),
                        image=item.get("image", ""),
                        new_hit=bool(item.get("new_hit", False)),
                        quantity=item.get("quantity", 0),
                    )
                )

            Product.objects.bulk_create(new_products, ignore_conflicts=True)

            # Explicit ids don't advance PostgreSQL's sequence, so future
            # inserts would collide with the seeded rows without this reset.
            table = Product._meta.db_table
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT setval(pg_get_serial_sequence(%s, 'id'), "
                    "COALESCE((SELECT MAX(id) FROM " + table + "), 1))",
                    [table],
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(new_products)} product(s), "
                f"skipped {len(existing_ids)} existing."
            )
        )
