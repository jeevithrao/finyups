import tempfile
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch
import setup_finyups as setup

class SetupTests(unittest.TestCase):
    def test_config_roundtrip_and_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            values = dict(setup.DEFAULTS, SEC_USER_AGENT="Tester test@example.invalid", FINYUPS_MARKET="india")
            setup.private_write(path, values)
            self.assertEqual(setup.read_config(path), values)
            self.assertEqual(setup.config(path, {"FINYUPS_MARKET": "us"})["FINYUPS_MARKET"], "us")

    def test_reject_unknown_or_duplicate_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            for content in ("PATH=/bad", "FINYUPS_MARKET=us\nFINYUPS_MARKET=india"):
                path.write_text(content)
                with self.assertRaises(ValueError):
                    setup.read_config(path)

    def test_reject_line_injection(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            with self.assertRaises(ValueError):
                setup.private_write(path, dict(setup.DEFAULTS, SEC_USER_AGENT="x\nFAKE=1"))
            self.assertFalse(path.exists())

    def test_worker_requires_config_and_profile_allowlist(self):
        self.assertEqual(setup.validate(setup.DEFAULTS), set())
        with self.assertRaises(ValueError):
            setup.validate(setup.DEFAULTS, worker=True)
        with self.assertRaises(ValueError):
            setup.validate(dict(setup.DEFAULTS, FINYUPS_DASHBOARD_CHAT_ID="12"))
        values = dict(setup.DEFAULTS, TELEGRAM_BOT_TOKEN="123:example", TELEGRAM_CHAT_IDS="12",
                      FINYUPS_DASHBOARD_CHAT_ID="12")
        self.assertEqual(setup.validate(values, worker=True), {12})

    def test_chat_discovery_private_and_exact(self):
        challenge = "/start setup_example"
        def update(chat_id, kind, text):
            return {"message": {"chat": {"id": chat_id, "type": kind}, "text": text}}
        data = [update(-2, "group", challenge), update(5, "private", "other"), update(7, "private", challenge)]
        self.assertEqual(setup.private_chat(data, challenge), 7)
        with self.assertRaises(ValueError):
            setup.private_chat(data + [update(8, "private", challenge)], challenge)

    def test_online_snapshot_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp)/"source.sqlite3", Path(tmp)/"backup.sqlite3"
            with sqlite3.connect(source) as db:
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("CREATE TABLE sample (value TEXT)")
                db.execute("INSERT INTO sample VALUES ('record')")
            values = dict(setup.DEFAULTS, FINYUPS_DATABASE=str(source))
            setup.backup(values, target)
            with sqlite3.connect(target) as db:
                self.assertEqual(db.execute("SELECT value FROM sample").fetchone()[0], "record")
            with self.assertRaises(FileExistsError):
                setup.backup(values, target)

    def test_offline_doctor_dashboard_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            values = dict(setup.DEFAULTS, FINYUPS_DATABASE=str(Path(tmp)/"test.sqlite3"))
            with patch("builtins.print"):
                self.assertEqual(setup.doctor(values, dashboard_only=True), 0)
                self.assertEqual(setup.doctor(values), 1)
            self.assertFalse(Path(values["FINYUPS_DATABASE"]).exists())

if __name__ == "__main__":
    unittest.main()
