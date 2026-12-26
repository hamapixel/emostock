#!/usr/bin/env python3
"""Read-only public HTTPS acceptance checks; no credentials or TLS bypass."""
import json
import sys
from http.cookies import SimpleCookie
from urllib.error import HTTPError
from urllib.parse import urlsplit, urljoin
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url):
    try:
        response = build_opener(NoRedirect()).open(
            Request(url, headers={"User-Agent": "EMOSTOCK-Recette/1.0"}), timeout=20
        )
    except HTTPError as error:
        response = error
    with response:
        return response.status, response.headers, response.read(2_000_000)


def verify(base, request=fetch):
    url = urlsplit(base)
    if (url.scheme != "https" or not url.hostname or url.username or url.password
            or url.port not in (None, 443) or url.path not in ("", "/")
            or url.query or url.fragment):
        raise ValueError("Indiquer uniquement l'origine publique HTTPS, sans chemin ni identifiants.")
    origin = f"https://{url.netloc}"

    def require(condition, label):
        if not condition:
            raise ValueError(label)
        print(f"OK — {label}")

    status, headers, _ = request(f"http://{url.hostname}/")
    location = urlsplit(urljoin(f"http://{url.hostname}/", headers.get("Location", "")))
    require(status in (301, 302, 307, 308) and location.scheme == "https"
            and location.hostname == url.hostname and location.port in (None, 443),
            "Redirection HTTP vers le domaine HTTPS")

    status, _, body = request(origin + "/")
    require(status == 200 and b"<html" in body.lower(), "Interface accessible en HTTPS")

    status, headers, body = request(origin + "/api/health/")
    require(status == 200 and json.loads(body).get("status") == "ok", "API et PostgreSQL disponibles")
    require("no-store" in headers.get("Cache-Control", "").lower(), "API non mise en cache")
    require("max-age=" in headers.get("Strict-Transport-Security", "").lower(),
            "Protection HSTS présente")

    status, headers, body = request(origin + "/api/bootstrap/")
    require(status == 200 and json.loads(body).get("user") is None, "Session anonyme")
    cookies = SimpleCookie()
    for value in headers.get_all("Set-Cookie", []):
        cookies.load(value)
    token = cookies.get("csrftoken")
    require(bool(token and token["secure"] and token["samesite"].lower() == "lax"),
            "Cookie CSRF sécurisé")

    status, headers, _ = request(origin + "/api/backups/")
    require(status in (401, 403), "Sauvegardes interdites aux visiteurs anonymes")
    require("no-store" in headers.get("Cache-Control", "").lower(), "Réponse privée non mise en cache")

    status, _, body = request(origin + "/api/manifest/")
    manifest = json.loads(body) if status == 200 else {}
    require(status == 200 and manifest.get("display") == "standalone", "Manifest PWA accessible")
    status, _, _ = request(origin + "/sw.js")
    require(status == 200, "Service worker accessible")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="https://client.exemple.ml")
    args = parser.parse_args()
    try:
        verify(args.url)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        print(f"ÉCHEC — {exc}", file=sys.stderr)
        sys.exit(1)
    print("Contrôles publics réussis. Poursuivre la recette authentifiée et la restauration.")
