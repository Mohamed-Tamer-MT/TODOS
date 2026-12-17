import tempfile
import unittest
from pathlib import Path

from passman.domain import VaultError
from passman.generator import generate_password
from passman.service import Vault
from passman.storage import SQLiteRepository

MASTER = "correct horse battery staple"


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "v.db"
        self.repo = SQLiteRepository(self.path)
        self.vault = Vault.create(self.repo, MASTER)

    def tearDown(self):
        self.repo.close()
        self.dir.cleanup()

    def test_round_trip_after_reopen(self):
        self.vault.add("example.com", "alice", "s3cret-value")
        found = Vault.unlock(self.repo, MASTER).search("EXAMPLE")
        self.assertEqual((found[0].username, found[0].password), ("alice", "s3cret-value"))

    def test_secrets_not_in_file(self):
        self.vault.add("example.com", "alice-user", "s3cret-value")
        raw = self.path.read_bytes()
        self.assertNotIn(b"s3cret-value", raw)
        self.assertNotIn(b"alice-user", raw)

    def test_wrong_master_password(self):
        with self.assertRaises(VaultError):
            Vault.unlock(self.repo, "not the password")

    def test_tampered_website_detected(self):
        self.vault.add("example.com", "alice", "s3cret-value")
        with self.repo._db:
            self.repo._db.execute("UPDATE credentials SET website = 'evil.com'")
        with self.assertRaises(VaultError):
            self.vault.search("evil")

    def test_generator(self):
        self.assertEqual(len(generate_password(32)), 32)
        with self.assertRaises(ValueError):
            generate_password(4)


if __name__ == "__main__":
    unittest.main()
