import hashlib
import io
import tempfile
import unittest
from unittest.mock import patch

from updater import Release, download_installer, parse_release


class UpdaterTests(unittest.TestCase):
    def release_data(self, digest=None):
        payload = b"installer bytes"
        return {
            "tag_name": "v0.4.4", "draft": False, "prerelease": False, "body": "Fixes",
            "assets": [{
                "name": "VEIL_VOICE_Setup_v0.4.4.exe", "state": "uploaded",
                "size": len(payload),
                "digest": "sha256:" + (digest or hashlib.sha256(payload).hexdigest()),
                "browser_download_url": "https://github.com/NotraceSoftwaree/VEIL-VOICE/releases/download/v0.4.4/VEIL_VOICE_Setup_v0.4.4.exe",
            }],
        }

    def test_accepts_only_newer_verified_installer_from_own_repo(self):
        data = self.release_data()
        self.assertIsNotNone(parse_release(data, "0.4.3"))
        self.assertIsNone(parse_release(data, "0.4.4"))
        data["assets"][0]["browser_download_url"] = "https://example.com/installer.exe"
        self.assertIsNone(parse_release(data, "0.4.3"))

    def test_download_checks_digest_and_size_before_publishing(self):
        payload = b"installer bytes"
        release = parse_release(self.release_data(), "0.4.3")
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {"LOCALAPPDATA": directory}):
            with patch("urllib.request.urlopen", return_value=io.BytesIO(payload)):
                installed = download_installer(release)
            self.assertEqual(installed.read_bytes(), payload)
            bad = Release(release.version, release.notes, release.url, release.size, "0" * 64)
            with patch("urllib.request.urlopen", return_value=io.BytesIO(payload)):
                with self.assertRaises(ValueError):
                    download_installer(bad)


if __name__ == "__main__":
    unittest.main()
