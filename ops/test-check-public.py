"""Exercise the public smoke checker without a network or real customer data."""
import contextlib
import importlib.util
import io
import unittest
from email.message import Message
from pathlib import Path

spec = importlib.util.spec_from_file_location("check_public", Path(__file__).with_name("check-public.py"))
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)

BASE = "https://client.example"


def response(status, body=b"", **headers):
    result = Message()
    for key, value in headers.items():
        result[key.replace("_", "-")] = value
    return status, result, body


def fixtures():
    return {
        "http://client.example/": response(301, Location=BASE + "/"),
        BASE + "/": response(200, b"<!doctype html><html>"),
        BASE + "/api/health/": response(200, b'{"status":"ok"}', Cache_Control="no-store",
                                       Strict_Transport_Security="max-age=31536000"),
        BASE + "/api/bootstrap/": response(200, b'{"user":null}',
                                           Set_Cookie="csrftoken=test; Secure; SameSite=Lax"),
        BASE + "/api/backups/": response(403, Cache_Control="no-store"),
        BASE + "/api/manifest/": response(200, b'{"display":"standalone"}'),
        BASE + "/sw.js": response(200, b"// worker"),
    }


class CheckerTests(unittest.TestCase):
    def verify(self, responses):
        with contextlib.redirect_stdout(io.StringIO()):
            checker.verify(BASE, responses.__getitem__)

    def test_secure_deployment(self):
        self.verify(fixtures())

    def test_reject_plain_http(self):
        values = fixtures()
        values["http://client.example/"] = response(200)
        with self.assertRaisesRegex(ValueError, "Redirection"):
            self.verify(values)

    def test_reject_wrong_redirect(self):
        values = fixtures()
        values["http://client.example/"] = response(301, Location="https://other.example/")
        with self.assertRaisesRegex(ValueError, "Redirection"):
            self.verify(values)

    def test_reject_unsecured_csrf_cookie(self):
        values = fixtures()
        values[BASE + "/api/bootstrap/"] = response(200, b'{"user":null}',
                                                   Set_Cookie="csrftoken=test; SameSite=Lax")
        with self.assertRaisesRegex(ValueError, "Cookie"):
            self.verify(values)

    def test_reject_public_backup(self):
        values = fixtures()
        values[BASE + "/api/backups/"] = response(200)
        with self.assertRaisesRegex(ValueError, "Sauvegardes"):
            self.verify(values)

    def test_reject_non_https_target(self):
        with self.assertRaises(ValueError):
            checker.verify("http://client.example", lambda _: self.fail("Unexpected request"))


if __name__ == "__main__":
    unittest.main()
