"""Live local-only voice processing with small, chunk-continuous filters."""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np
from scipy.signal import butter, sosfilt


@dataclass(frozen=True)
class VoiceParams:
    pitch: float = -4.0            # semitones
    low_cut: int = 180             # Hz
    high_cut: int = 4200           # Hz
    drive: float = 0.12           # 0..1
    robot: float = 0.0            # 0..1
    gain_db: float = 0.0          # dB
    gate_db: float = -62.0        # dBFS
    grain_ms: float = 67.0        # pitch shifter window
    robot_hz: float = 74.0        # ring modulator carrier
    tremolo: float = 0.0         # 0..1
    tremolo_hz: float = 5.0      # Hz
    crush_bits: int = 16         # 4..16, 16 disables quantization
    warmth_db: float = 0.0       # low speech band, -9..9 dB
    presence_db: float = 0.0     # intelligibility band, -9..9 dB
    compression: float = 0.0     # gentle voice-level control, 0..1


PRESETS: dict[str, VoiceParams] = {
    "Тень": VoiceParams(-4.5, 230, 3300, 0.22, 0.10, 1.0, -59),
    "Бас": VoiceParams(-7.0, 85, 5800, 0.08, 0.0, 0.0, -65),
    "Высокий": VoiceParams(5.0, 140, 6400, 0.04, 0.0, 0.0, -65),
    "Радио": VoiceParams(-2.0, 370, 2800, 0.36, 0.0, 1.0, -57),
    "Синтетик": VoiceParams(3.5, 180, 4700, 0.16, 0.52, 1.0, -60),
    "Робот": VoiceParams(-3.0, 150, 4900, 0.21, 0.85, 1.0, -61),
    "Фантом": VoiceParams(6.0, 350, 4100, 0.17, 0.25, -1.0, -58),
    "Аноним": VoiceParams(-9.0, 380, 2350, 0.48, 0.48, 2.0, -54),
    "Маска": VoiceParams(-10.0, 300, 2850, 0.36, 0.32, 1.0, -57, 55, 97, 0.19, 5.5, 11),
    "Космос": VoiceParams(4.0, 220, 3000, 0.19, 0.68, 0.0, -59),
    "Винтаж": VoiceParams(-1.0, 450, 2450, 0.55, 0.0, 1.0, -57),
    "Диктор": VoiceParams(-1.5, 90, 6500, 0.04, 0, 0, -66, warmth_db=3, presence_db=2, compression=0.55),
    "Кибер": VoiceParams(2.0, 200, 4400, 0.14, 0.22, 0, -60, warmth_db=-2, presence_db=3),
    "Эфир": VoiceParams(4.0, 280, 5200, 0.03, 0, 1, -67, warmth_db=-4, presence_db=4, compression=0.35),
    "Свой": VoiceParams(),
}


class GranularPitchShifter:
    """Two 50%-overlapped, windowed delay heads. Suitable for live speech.

    Pitch is shifted without requiring the ~1 second offline buffering of some
    high quality shifters. This lightweight method trades fidelity for latency.
    """

    def __init__(self, sample_rate: int, semitones: float, grain_ms: float = 67.0):
        self.rate = int(sample_rate)
        self.ratio = 2.0 ** (float(semitones) / 12.0)
        self.grain = max(512, int(self.rate * grain_ms / 1000))
        self.min_delay = 32
        self.size = max(16384, 4 * self.grain)
        self.buf = np.zeros(self.size, dtype=np.float32)
        self.counter = 0

    def _head(self, t: np.ndarray, offset: float) -> tuple[np.ndarray, np.ndarray]:
        phase = np.mod(t / self.grain + offset, 1.0)
        delta = abs(self.ratio - 1.0) * self.grain
        if self.ratio >= 1.0:
            delay = self.min_delay + delta * (1.0 - phase)
        else:
            delay = self.min_delay + delta * phase
        pos = t - delay
        idx0 = np.floor(pos).astype(np.int64)
        frac = (pos - idx0).astype(np.float32)
        # The Hann-like crossfade goes to zero at every grain discontinuity.
        envelope = np.sin(np.pi * phase) ** 2
        left = self.buf[np.mod(idx0, self.size)]
        right = self.buf[np.mod(idx0 + 1, self.size)]
        return (left + (right - left) * frac), envelope

    def process(self, x: np.ndarray) -> np.ndarray:
        if not len(x):
            return x
        if abs(self.ratio - 1.0) < 0.001:
            return x
        n = len(x)
        t_int = np.arange(self.counter, self.counter + n, dtype=np.int64)
        self.buf[np.mod(t_int, self.size)] = x
        t = t_int.astype(np.float64)
        a, wa = self._head(t, 0.0)
        b, wb = self._head(t, 0.5)
        self.counter += n
        return (a * wa + b * wb).astype(np.float32)


class VoiceProcessor:
    def __init__(self, sample_rate: int, params: VoiceParams):
        self.rate = int(sample_rate)
        self.params = params
        self.shift = GranularPitchShifter(self.rate, params.pitch, params.grain_ms)
        high = min(params.high_cut, int(self.rate * 0.44))
        low = min(params.low_cut, high - 100)
        self.sos = butter(3, [low, high], btype="bandpass", fs=self.rate, output="sos")
        self.zi = np.zeros((len(self.sos), 2), dtype=np.float64)
        self.robot_index = 0
        self.envelope = 0.0
        self.gate_threshold = 10 ** (params.gate_db / 20.0)
        self.gain = 10 ** (params.gain_db / 20.0)
        self.low_sos = butter(1, 420, btype="lowpass", fs=self.rate, output="sos")
        self.presence_sos = butter(1, [1500, 3800], btype="bandpass", fs=self.rate, output="sos")
        self.low_zi = np.zeros((len(self.low_sos), 2), dtype=np.float64)
        self.presence_zi = np.zeros((len(self.presence_sos), 2), dtype=np.float64)

    def process(self, audio: np.ndarray) -> np.ndarray:
        x = audio.astype(np.float32, copy=False)
        if len(x) == 0:
            return x
        # Smoothed voice/noise gate, with no noise substituted for speech.
        # 24 ms envelope follower; chunk-continuous state.
        rectify = np.abs(x).astype(np.float64)
        # scipy SOS highpass/lowpass filter, preserves filter memory per chunk
        y, self.zi = sosfilt(self.sos, x, zi=self.zi)
        y = self.shift.process(y.astype(np.float32))

        if self.params.warmth_db:
            low_band, self.low_zi = sosfilt(self.low_sos, y, zi=self.low_zi)
            y = y + (10 ** (self.params.warmth_db / 20) - 1) * low_band
        if self.params.presence_db:
            speech_band, self.presence_zi = sosfilt(self.presence_sos, y, zi=self.presence_zi)
            y = y + (10 ** (self.params.presence_db / 20) - 1) * speech_band

        if self.params.robot > 0:
            t = np.arange(self.robot_index, self.robot_index + len(y), dtype=np.float64)
            carrier = np.cos(2 * np.pi * self.params.robot_hz * t / self.rate)
            wet = y * carrier.astype(np.float32)
            y = (1.0 - self.params.robot) * y + self.params.robot * wet
        self.robot_index += len(y)

        if self.params.drive > 0:
            k = 1.0 + self.params.drive * 7.0
            y = np.tanh(y * k) / np.tanh(k)

        if self.params.tremolo > 0:
            t = np.arange(self.robot_index - len(y), self.robot_index, dtype=np.float64)
            pulse = 0.5 + 0.5 * np.cos(2 * np.pi * self.params.tremolo_hz * t / self.rate)
            y *= ((1.0 - self.params.tremolo) + self.params.tremolo * pulse).astype(np.float32)

        if self.params.crush_bits < 16:
            steps = float(2 ** max(4, self.params.crush_bits - 1))
            y = np.round(y * steps) / steps

        if self.params.compression:
            strength = 1.0 + 3.0 * self.params.compression
            y = np.tanh(y * strength) / np.tanh(strength)

        # Per-sample smoothed envelope; calculated from original mic, not post-FX.
        # lfilter is much faster than a Python sample loop.
        from scipy.signal import lfilter
        alpha = np.exp(-1.0 / (self.rate * 0.024))
        env, state = lfilter([1 - alpha], [1, -alpha], rectify, zi=[self.envelope])
        self.envelope = float(state[0])
        gate = np.clip(env / max(self.gate_threshold, 0.00001), 0.0, 1.0)
        gate *= gate
        y = y * gate.astype(np.float32) * self.gain
        return np.clip(y, -0.96, 0.96).astype(np.float32, copy=False)
