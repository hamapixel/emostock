"""Isolate the in-process Django test client from the real HTTPS deployment.

Only manage.py test uses this runner. Production WSGI retains its TLS policy.
Security tests can explicitly re-enable redirects with override_settings.
"""
from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import override_settings
from django.test.runner import DiscoverRunner


class EmostockTestRunner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        self._test_files = TemporaryDirectory(prefix="emostock-tests-")
        root = Path(self._test_files.name)
        backups = root / "backups"
        control = root / "backup-control"
        backups.mkdir()
        control.mkdir()
        self._test_overrides = override_settings(
            SECURE_SSL_REDIRECT=False,
            BACKUP_DIRECTORY=backups,
            BACKUP_CONTROL_DIRECTORY=control,
        )
        try:
            self._test_overrides.enable()
        except BaseException:
            self._test_files.cleanup()
            super().teardown_test_environment()
            raise

    def teardown_test_environment(self, **kwargs):
        try:
            self._test_overrides.disable()
        finally:
            try:
                self._test_files.cleanup()
            finally:
                super().teardown_test_environment(**kwargs)
