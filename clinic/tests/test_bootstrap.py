from unittest import mock

from django.test import TestCase, override_settings

from clinic.bootstrap import bootstrap


@override_settings(AUTO_BOOTSTRAP=True)
class BootstrapTests(TestCase):
    def test_postgres_takes_a_transaction_level_lock(self):
        # Neon's pooled URL runs PgBouncer in transaction mode, where a session-level
        # advisory lock can stay held after "unlock" and stall the next cold start.
        steps = []
        cursor = mock.MagicMock()
        cursor.__enter__.return_value.execute.side_effect = lambda sql, params: steps.append(sql)
        postgres = mock.MagicMock(vendor="postgresql")
        postgres.cursor.return_value = cursor
        with (
            mock.patch("clinic.bootstrap.connection", postgres),
            mock.patch("clinic.bootstrap.connections"),
            mock.patch("clinic.bootstrap._migrate_and_seed", side_effect=lambda: steps.append("migrate and seed")),
        ):
            bootstrap()
        self.assertEqual(steps, ["SELECT pg_advisory_xact_lock(%s)", "migrate and seed"])

    def test_sqlite_needs_no_lock(self):
        with (
            mock.patch("clinic.bootstrap.connections"),
            mock.patch("clinic.bootstrap._migrate_and_seed") as migrate_and_seed,
        ):
            bootstrap()
        migrate_and_seed.assert_called_once()
