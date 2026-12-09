import unittest

from audio_engine import is_multichannel_cable, is_standard_cable_input


class RoutingTests(unittest.TestCase):
    def test_discord_uses_standard_cable_pair(self):
        standard = {"name": "CABLE Input (VB-Audio Virtual Cable)"}
        multichannel = {"name": "CABLE In 16ch (VB-Audio Virtual Cable)"}
        self.assertTrue(is_standard_cable_input(standard))
        self.assertFalse(is_multichannel_cable(standard))
        self.assertTrue(is_multichannel_cable(multichannel))
        self.assertFalse(is_standard_cable_input(multichannel))


if __name__ == "__main__":
    unittest.main()
