"""Static checks for secure PC-only and LAN Compose overlays."""
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parent.parent


class ComposeLoader(yaml.SafeLoader):
    pass


ComposeLoader.add_constructor("!reset", lambda loader, node: loader.construct_sequence(node))


def config(name):
    return yaml.load((ROOT / name).read_text(), Loader=ComposeLoader)


class LocalConfigTests(unittest.TestCase):
    def test_local_publishes_only_loopback_https(self):
        local = config("compose.local-secure.yaml")
        self.assertEqual(set(local["services"]), {"frontend", "gateway"})
        self.assertEqual(local["services"]["frontend"]["ports"], [])
        gateway = local["services"]["gateway"]
        self.assertEqual(gateway["ports"], ["127.0.0.1:${LOCAL_HTTPS_PORT:-8443}:${LOCAL_HTTPS_PORT:-8443}"])
        self.assertEqual(gateway["depends_on"]["frontend"]["condition"], "service_healthy")
        self.assertEqual(gateway["restart"], "unless-stopped")
        caddy = (ROOT / "ops/Caddyfile.local").read_text()
        self.assertIn("https://localhost:", caddy)
        self.assertIn("tls internal", caddy)
        self.assertIn("reverse_proxy frontend:8080", caddy)

    def test_same_data_and_certificates_as_lan(self):
        local = config("compose.local-secure.yaml")
        lan = config("compose.lan-secure.yaml")
        self.assertEqual(local["volumes"], lan["volumes"])
        self.assertEqual(local["services"]["gateway"]["volumes"][1:], lan["services"]["gateway"]["volumes"][1:])
        production = config("compose.production.yaml")
        self.assertTrue(all(s["restart"] == "unless-stopped" for s in production["services"].values()))

    def test_local_script_no_network_detection_and_no_default_build(self):
        script = (ROOT / "ops/start-local.ps1").read_text()
        self.assertNotIn("Get-NetIPAddress", script)
        self.assertNotIn("LAN_IP", script)
        self.assertIn("compose.local-secure.yaml", script)
        self.assertIn("https://localhost:$HttpsPort", script)
        self.assertIn("'--no-build', '--pull', 'never'", script)
        self.assertNotIn("down -v", script)
        self.assertNotIn("volume rm", script)
        self.assertIn("caddy validate", script)


if __name__ == "__main__":
    unittest.main()
