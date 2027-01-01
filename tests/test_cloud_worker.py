import tempfile
from pathlib import Path
import unittest

from cloud_worker import is_data_mount, prepare

class CloudWorkerTests(unittest.TestCase):
    def test_mount_detection_exact(self):
        self.assertTrue(is_data_mount("1 0 8:1 / /data rw - ext4 /dev/sda rw"))
        self.assertFalse(is_data_mount("1 0 8:1 / /data-other rw - ext4 /dev/sda rw"))
        self.assertFalse(is_data_mount("1 0 8:1 / / rw - ext4 /dev/sda rw"))

    def test_preflight_requires_mount_and_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            env = {"FINYUPS_DATABASE": str(path/"finyups.sqlite3"),
                   "TELEGRAM_BOT_TOKEN": "123:example", "TELEGRAM_CHAT_IDS": "123"}
            with self.assertRaisesRegex(ValueError, "Persistent volume"):
                prepare(env, path, "1 0 8:1 / / rw - ext4 /dev/sda rw")
            info = f"1 0 8:1 / {path} rw - ext4 /dev/sda rw"
            self.assertEqual(prepare(env, path, info)["FINYUPS_DATABASE"], env["FINYUPS_DATABASE"])
            self.assertFalse((path/"finyups.sqlite3").exists())
            with self.assertRaises(ValueError):
                prepare({**env, "TELEGRAM_CHAT_IDS": ""}, path, info)
            with self.assertRaisesRegex(ValueError, "Cloud database"):
                prepare({**env, "FINYUPS_DATABASE": "finyups.sqlite3"}, path, info)

if __name__ == "__main__":
    unittest.main()
