"""Prepare the database when the app boots on Vercel.

* SQLite in /tmp (no database configured): every new serverless instance
  starts with an empty file, so we migrate and load the demo data.
* PostgreSQL: apply pending migrations (guarded by an advisory lock so that
  instances starting at the same time do not race) and seed an empty database.
  The lock is transaction-level: Neon's pooled URL runs PgBouncer in transaction
  mode, which sends each transaction to any server connection, so a session lock
  could outlive its unlock and stall the next cold start.
"""

import logging
import os
import time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection, connections, transaction

logger = logging.getLogger("clinic")

ADVISORY_LOCK_KEY = 8_152_042_026


def bootstrap() -> None:
    if not settings.AUTO_BOOTSTRAP:
        return
    started = time.monotonic()
    try:
        if connection.vendor == "postgresql":
            # Released when the transaction ends, whichever server connection it ran on.
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_xact_lock(%s)", [ADVISORY_LOCK_KEY])
                _migrate_and_seed()
        else:
            _migrate_and_seed()
        _ensure_superuser()
    except Exception:  # keep the app importable so errors show up in the logs
        logger.exception("Database bootstrap failed")
    else:
        logger.info("Database ready in %.2fs", time.monotonic() - started)
    finally:
        connections.close_all()


def _migrate_and_seed() -> None:
    call_command("migrate", interactive=False, verbosity=0)

    from .demo import ensure_demo_user, seed_demo
    from .models import Service

    seed_empty = os.environ.get("SEED_DEMO_DATA", "1").lower() not in {"0", "false", "no", "off"}
    if seed_empty and not Service.objects.exists():
        logger.info("Seeded demo data: %s", seed_demo())
    elif settings.DEMO_MODE:
        ensure_demo_user()


def _ensure_superuser() -> None:
    username = os.environ.get("DJANGO_SUPERUSER_USERNAME")
    password = os.environ.get("DJANGO_SUPERUSER_PASSWORD")
    if not (username and password):
        return
    User = get_user_model()
    if not User.objects.filter(username=username).exists():
        User.objects.create_superuser(
            username=username, email=os.environ.get("DJANGO_SUPERUSER_EMAIL", ""), password=password
        )
        logger.info("Created superuser %s", username)
