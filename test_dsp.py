"""Tests that need no audio hardware or UI."""
import unittest
import numpy as np
from dsp import VoiceParams, VoiceProcessor, PRESETS, GranularPitchShifter


class TestDSP(unittest.TestCase):
    def test_presets_stream(self):
        for preset in PRESETS.values():
            with self.subTest(preset=preset):
                engine = VoiceProcessor(48000, preset)
                blocks = []
                for i in range(5):
                    x = np.random.default_rng(i).normal(0, .02, 512).astype(np.float32)
                    blocks.append(engine.process(x))
                self.assertTrue(all(y.shape == (512,) for y in blocks))
                self.assertTrue(all(np.all(np.isfinite(y)) for y in blocks))
                self.assertTrue(all(np.max(abs(y)) <= .96 for y in blocks))

    def test_pitch_moves_frequency(self):
        sample_rate = 48000
        frames = np.arange(sample_rate * 2)
        x = (np.sin(2 * np.pi * 250 * frames / sample_rate) * .2).astype(np.float32)
        for semitones in (-7, 5):
            with self.subTest(semitones=semitones):
                shifter = GranularPitchShifter(sample_rate, semitones)
                out = np.concatenate([shifter.process(x[i:i+512]) for i in range(0, len(x), 512)])[sample_rate:]
                spectrum = abs(np.fft.rfft(out * np.hanning(len(out))))
                freqs = np.fft.rfftfreq(len(out), d=1/sample_rate)
                peak = freqs[np.argmax(spectrum)]
                self.assertLess(abs(peak - 250 * 2**(semitones / 12)), 18)

    def test_silence_remains_silent(self):
        for preset in PRESETS.values():
            dsp = VoiceProcessor(48000, preset)
            for _ in range(2):
                self.assertTrue(np.all(dsp.process(np.zeros(512, dtype=np.float32)) == 0))


if __name__ == '__main__':
    unittest.main()
