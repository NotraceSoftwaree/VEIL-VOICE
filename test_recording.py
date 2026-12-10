import tempfile
import unittest
import wave

import numpy as np

from recording import WaveRecorder


class RecordingTests(unittest.TestCase):
    def test_processed_blocks_are_written_as_mono_pcm_wav(self):
        with tempfile.TemporaryDirectory() as folder:
            recorder = WaveRecorder(folder, 48000)
            path = recorder.start()
            recorder.push(np.array([0.0, 0.5, -0.5, 1.2], dtype=np.float32))
            self.assertEqual(recorder.stop(), path)
            with wave.open(str(path), "rb") as wav:
                self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, 48000))
                samples = np.frombuffer(wav.readframes(4), dtype="<i2")
                self.assertEqual(len(samples), 4)
                self.assertGreater(samples[1], 16000)
                self.assertLess(samples[2], -16000)
                self.assertEqual(samples[3], 32767)

    def test_recordings_get_unique_names(self):
        with tempfile.TemporaryDirectory() as folder:
            first = WaveRecorder(folder, 44100)
            first.start()
            first.stop()
            second = WaveRecorder(folder, 44100)
            second.start()
            second.stop()
            self.assertNotEqual(first.path, second.path)
