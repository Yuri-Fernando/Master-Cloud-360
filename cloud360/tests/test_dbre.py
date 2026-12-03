from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = ROOT / "cloud360/labs/dbre/migrations"
NEGATIVE = ROOT / "cloud360/labs/dbre/negative"
MODULE = ROOT / "cloud360/iac/postgres"
VERSIONED = re.compile(r"V([0-9]+)__[a-z0-9_]+\.sql")


class FlywayMigrationTests(unittest.TestCase):
    def test_versions_are_contiguous_and_named_for_flyway(self):
        names = sorted(path.name for path in MIGRATIONS.glob("*.sql"))
        versions = sorted(int(VERSIONED.fullmatch(name)[1]) for name in names)
        self.assertEqual(versions, list(range(1, len(versions) + 1)))
        self.assertTrue(all(VERSIONED.fullmatch(name) for name in names), names)

    def test_negative_case_is_outside_the_applied_location_and_after_the_latest(self):
        latest = max(int(VERSIONED.fullmatch(path.name)[1]) for path in MIGRATIONS.glob("*.sql"))
        negative = [int(VERSIONED.fullmatch(path.name)[1]) for path in NEGATIVE.glob("*.sql")]
        self.assertEqual(negative, [latest + 1])
        self.assertFalse(set(path.name for path in NEGATIVE.glob("*.sql")) & set(p.name for p in MIGRATIONS.glob("*")))

    def test_migrations_never_drop_or_truncate_data(self):
        for path in MIGRATIONS.glob("*.sql"):
            text = path.read_text(encoding="utf-8").upper()
            with self.subTest(path=path.name):
                self.assertNotRegex(text, r"\b(DROP\s+TABLE|TRUNCATE|DELETE\s+FROM)\b")


class ComposeDbreTests(unittest.TestCase):
    def test_dbre_profile_is_ephemeral_without_host_ports(self):
        text = (ROOT / "cloud360/labs/compose.yml").read_text(encoding="utf-8")
        block = text.split("  pg-dbre:", 1)[1].split("\n  flyway:", 1)[0]
        self.assertIn('tmpfs: ["/var/lib/postgresql/data"]', block)
        self.assertNotIn("ports:", block)
        flyway = text.split("\n  flyway:", 1)[1].split("\n  # ---", 1)[0]
        self.assertIn("image: flyway/flyway:10.10.0", flyway)
        self.assertIn(":ro", flyway)


class FailClosedIacTests(unittest.TestCase):
    def test_provider_has_no_real_aws_path(self):
        provider = (MODULE / "provider.tf").read_text(encoding="utf-8")
        variables = (MODULE / "variables.tf").read_text(encoding="utf-8")
        self.assertIn('access_key                  = "test"', provider)
        self.assertNotRegex(provider, r"\b(profile|shared_credentials_files|assume_role)\b")
        endpoint = variables.split('variable "emulator_endpoint"', 1)[1].split("\nvariable", 1)[0]
        self.assertNotRegex(endpoint, r"\n\s*default\s*=")
        pattern = re.search(r'regex\("(.+?)", var\.emulator_endpoint\)', endpoint)[1]
        self.assertTrue(re.fullmatch(pattern, "http://127.0.0.1:14566"))
        for bad in ("https://rds.us-east-1.amazonaws.com", "http://10.0.0.5:4566", "http://127.0.0.1"):
            self.assertIsNone(re.fullmatch(pattern, bad), bad)

    def test_database_controls_are_not_optional(self):
        main = (MODULE / "main.tf").read_text(encoding="utf-8")
        for control in ("storage_encrypted = true", "manage_master_user_password = true",
                        "publicly_accessible    = false", "iam_database_authentication_enabled = true",
                        'value = "1"'):
            with self.subTest(control=control):
                self.assertIn(control, main)
        self.assertNotIn("0.0.0.0/0", main)


if __name__ == "__main__":
    unittest.main()
