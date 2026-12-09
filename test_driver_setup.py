"""Checks safe handling of a locally supplied driver package."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from driver_setup import ARCHIVE_NAME, DOWNLOAD_URL, launch_driver_setup, prepare_driver_setup


class TestDriverPackage(unittest.TestCase):
    def test_missing_package_opens_official_page(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / ARCHIVE_NAME
            with patch("driver_setup.archive_path", return_value=archive), \
                 patch("driver_setup.sys.platform", "win32"), \
                 patch("driver_setup.webbrowser.open", return_value=True) as open_page:
                self.assertFalse(launch_driver_setup())
                open_page.assert_called_once_with(DOWNLOAD_URL)

    def test_modified_package_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / ARCHIVE_NAME
            archive.write_bytes(b"not the official archive")
            with patch("driver_setup.archive_path", return_value=archive):
                with self.assertRaisesRegex(ValueError, "повреждён"):
                    prepare_driver_setup()


if __name__ == "__main__":
    unittest.main()
