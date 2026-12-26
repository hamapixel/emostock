"""Static parity/security check of the production and Coolify manifests.
Development-only dependency: PyYAML. Does not start containers."""
from pathlib import Path
import copy
import unittest
import yaml

ROOT = Path(__file__).resolve().parent.parent


class CoolifyConfigTests(unittest.TestCase):
    def setUp(self):
        self.production = yaml.safe_load((ROOT / "compose.production.yaml").read_text())
        self.coolify = yaml.safe_load((ROOT / "compose.coolify.yaml").read_text())

    def test_exact_parity_except_deployment_specific_changes(self):
        expected = copy.deepcopy(self.production)
        frontend = expected["services"]["frontend"]
        del frontend["ports"]
        frontend["expose"] = ["8080"]
        backup = expected["services"]["backup"]
        del backup["image"]
        backup["build"] = {"context": "./ops", "dockerfile": "Dockerfile.backup"}
        backup["environment"]["BACKUP_INTERVAL_SECONDS"] = "${BACKUP_INTERVAL_SECONDS:-7200}"
        backup["volumes"].remove("./ops:/ops:ro")
        self.assertEqual(self.coolify, expected)

    def test_no_port_published(self):
        for service in self.coolify["services"].values():
            self.assertNotIn("ports", service)
            self.assertNotIn("network_mode", service)
        self.assertEqual(self.coolify["services"]["frontend"]["expose"], ["8080"])

    def test_private_storage_and_immutable_backup_scripts(self):
        services = self.coolify["services"]
        self.assertEqual(set(self.coolify["volumes"]), {"pgdata", "backup_data", "backup_control"})
        self.assertIn("backup_data:/backups:ro", services["backend"]["volumes"])
        self.assertIn("backup_data:/backups", services["backup"]["volumes"])
        text = (ROOT / "ops/Dockerfile.backup").read_text()
        self.assertIn("COPY backup.sh backup-health.sh test-backup-health.sh /ops/", text)


if __name__ == "__main__":
    unittest.main()
