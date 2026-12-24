import os
import runpy
import warnings
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase

DATABASE_URL = "postgresql://clinic:pa55word@db.example.com/clinic?sslmode=require"


def load_settings(**env):
    """Run config/settings.py afresh with only the given deployment variables set."""
    deployment = {"DJANGO_SECRET_KEY", "DATABASE_URL", "POSTGRES_URL", "VERCEL"}
    environ = {name: value for name, value in os.environ.items() if name not in deployment}
    with mock.patch.dict(os.environ, {**environ, **env}, clear=True), warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        values = runpy.run_path(str(settings.BASE_DIR / "config" / "settings.py"))
    return values, [str(warning.message) for warning in caught]


class SecretKeyTests(SimpleTestCase):
    def test_a_set_key_wins(self):
        values, _ = load_settings(DJANGO_SECRET_KEY="chosen-key", DATABASE_URL=DATABASE_URL)
        self.assertEqual(values["SECRET_KEY"], "chosen-key")

    def test_a_shared_database_gives_a_private_key(self):
        values, messages = load_settings(VERCEL="1", DATABASE_URL=DATABASE_URL)
        key = values["SECRET_KEY"]
        self.assertNotEqual(key, values["_INSECURE_DEFAULT_KEY"])
        self.assertNotIn("pa55word", key)
        self.assertEqual(messages, [])
        # Every server instance must get the same key, or logins would fail between them.
        self.assertEqual(key, load_settings(VERCEL="1", DATABASE_URL=DATABASE_URL)[0]["SECRET_KEY"])
        other = DATABASE_URL.replace("pa55word", "another")
        self.assertNotEqual(key, load_settings(VERCEL="1", DATABASE_URL=other)[0]["SECRET_KEY"])

    def test_the_public_demo_key_is_the_last_resort_and_warns(self):
        values, messages = load_settings(VERCEL="1")
        self.assertEqual(values["SECRET_KEY"], values["_INSECURE_DEFAULT_KEY"])
        self.assertIn("DJANGO_SECRET_KEY is not set", " ".join(messages))
