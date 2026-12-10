import unittest
from types import SimpleNamespace

from audio_defaults import DefaultCaptureSession, JOURNAL_KEY


class Settings:
    def __init__(self):
        self.data = {}

    def value(self, key, default=""):
        return self.data.get(key, default)

    def setValue(self, key, value):
        self.data[key] = value

    def sync(self):
        pass


class Backend:
    def __init__(self):
        self.defaults = {0: "mic", 1: "mic", 2: "headset"}
        self.set_calls = []
        self.devices = [
            SimpleNamespace(id="mic", FriendlyName="Physical microphone"),
            SimpleNamespace(id="headset", FriendlyName="Headset microphone"),
            SimpleNamespace(id="cable", FriendlyName="CABLE Output (VB-Audio Virtual Cable)"),
        ]

    def current(self, role):
        return self.defaults[role]

    def active_capture_devices(self):
        return self.devices

    def set(self, endpoint_id, role):
        self.set_calls.append((endpoint_id, role))
        self.defaults[role] = endpoint_id


class DefaultCaptureTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.backend = Backend()
        self.session = DefaultCaptureSession(self.settings, self.backend)

    def test_restores_each_recording_role_and_never_changes_render(self):
        self.assertTrue(self.session.activate())
        self.assertEqual(self.backend.defaults, {0: "cable", 1: "cable", 2: "cable"})
        self.assertTrue(self.session.restore())
        self.assertEqual(self.backend.defaults, {0: "mic", 1: "mic", 2: "headset"})

    def test_user_change_is_not_overwritten(self):
        self.session.activate()
        self.backend.defaults[1] = "headset"
        self.session.restore()
        self.assertEqual(self.backend.defaults, {0: "mic", 1: "headset", 2: "headset"})

    def test_next_launch_recovers_after_crash(self):
        self.session.activate()
        self.assertTrue(self.settings.value(JOURNAL_KEY))
        DefaultCaptureSession(self.settings, self.backend).restore()
        self.assertEqual(self.backend.defaults, {0: "mic", 1: "mic", 2: "headset"})
        self.assertFalse(self.settings.value(JOURNAL_KEY))

    def test_missing_cable_does_not_change_defaults(self):
        self.backend.devices.pop()
        self.assertFalse(self.session.activate())
        self.assertEqual(self.backend.defaults, {0: "mic", 1: "mic", 2: "headset"})

    def test_restores_selected_real_mic_when_cable_was_already_default(self):
        self.backend.defaults = {0: "cable", 1: "cable", 2: "cable"}
        self.assertTrue(self.session.activate("Physical microphone"))
        self.assertEqual(self.backend.set_calls, [])
        self.assertTrue(self.session.restore())
        self.assertEqual(self.backend.defaults, {0: "mic", 1: "mic", 2: "mic"})


if __name__ == "__main__":
    unittest.main()
