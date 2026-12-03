import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import timer_app
import timer_updater


class TimerUpdaterTests(unittest.TestCase):
    def test_version_comparison(self):
        self.assertTrue(timer_updater.is_newer_version("v1.1.0", "1.0.0"))
        self.assertTrue(timer_updater.is_newer_version("1.0.1", "1.0.0"))
        self.assertFalse(timer_updater.is_newer_version("v1.0.0", "1.0.0"))
        self.assertFalse(timer_updater.is_newer_version("0.9.9", "1.0.0"))

    def test_check_for_update_parses_release(self):
        payload = json.dumps({
            "tag_name": "v1.2.0",
            "body": "Perbaikan UI",
            "assets": [
                {
                    "name": "Timer.exe",
                    "browser_download_url": "https://example.com/Timer.exe",
                    "size": 10240000,
                }
            ],
        }).encode("utf-8")

        class FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.close()

        with patch("urllib.request.urlopen", return_value=FakeResp(payload)):
            res = timer_updater.check_for_update("Mubaleghjoss/timer-public", "1.0.0")

        self.assertTrue(res["ok"])
        self.assertTrue(res["has_update"])
        self.assertEqual(res["latest_version"], "1.2.0")
        self.assertEqual(res["download_url"], "https://example.com/Timer.exe")

    def test_parse_time_input(self):
        self.assertEqual(timer_app.parse_time_input("10:00"), 600)
        self.assertEqual(timer_app.parse_time_input("5m"), 300)
        self.assertEqual(timer_app.parse_time_input("90"), 90)


if __name__ == "__main__":
    unittest.main()
