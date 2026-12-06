"""
WSGI config for the Ivory & Oak Dental project.

Vercel reads ``WSGI_APPLICATION`` from the settings and serves ``application``.
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_wsgi_application()

# On Vercel: create/migrate the database and load demo data on cold start.
from clinic.bootstrap import bootstrap  # noqa: E402

bootstrap()

app = application
