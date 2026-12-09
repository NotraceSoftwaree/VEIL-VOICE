"""Physical microphone -> local DSP -> virtual playback endpoint.

The VB-CABLE recording endpoint acts as the microphone for arbitrary apps.
No sound files, audio buffers on disk, telemetry or network calls.
"""
from __future__ import annotations

import threading
import numpy as np
import sounddevice as sd

from dsp import VoiceParams, VoiceProcessor


VIRTUAL_OUTPUT_TOKENS = (
    "cable input", "cable in", "voicemeeter input", "virtual", "vb-audio", "blackhole",
)


def query_audio_devices(reinitialize=False):
    if reinitialize:
        # PortAudio keeps a device snapshot while a process is running.  Only
        # call this with no open stream, after a driver was added or removed.
        sd._terminate()
        sd._initialize()
    devices = sd.query_devices()
    results = []
    for idx, item in enumerate(devices):
        api = sd.query_hostapis(int(item["hostapi"]))["name"]
        results.append({
            "id": idx,
            "name": item["name"],
            "hostapi": int(item["hostapi"]),
            "api": api,
            "inputs": int(item["max_input_channels"]),
            "outputs": int(item["max_output_channels"]),
            "signature": f'{item["name"]}||{api}',
        })
    return results


def looks_virtual(device):
    text = device["name"].casefold()
    return any(token in text for token in VIRTUAL_OUTPUT_TOKENS)


def is_multichannel_cable(device):
    """The 16-channel VB-CABLE endpoint is not the normal Discord microphone path."""
    return "cable in 16ch" in device["name"].casefold()


def is_standard_cable_input(device):
    return "cable input" in device["name"].casefold() and not is_multichannel_cable(device)


def is_default_device_alias(device):
    """Exclude Windows compatibility aliases when choosing a physical mic."""
    text = device["name"].casefold()
    return any(token in text for token in (
        "sound mapper", "переназначение звуковых устр",
        "primary sound capture", "первичный драйвер записи",
    ))


class AudioEngine:
    def __init__(self):
        self.stream = None
        self.processor = None
        self.params = VoiceParams()
        self.input_level = 0.0
        self.output_level = 0.0
        self.status = ""
        self.error = ""
        self.muted = False
        self.samplerate = 48000
        self._lock = threading.RLock()

    @property
    def running(self):
        return self.stream is not None and self.stream.active

    def configure(self, params: VoiceParams):
        self.params = params
        # Construct on UI thread. Swap atomic reference in the callback.
        if self.stream is not None:
            self.processor = VoiceProcessor(self.samplerate, params)

    def _callback(self, indata, outdata, frames, time_info, callback_status):
        # Privacy-first: output starts muted and stays muted on every exception.
        outdata.fill(0)
        if callback_status:
            self.status = str(callback_status)
        try:
            self.input_level = float(np.sqrt(np.mean(indata[:, 0] ** 2)))
            if self.muted or self.processor is None:
                self.output_level = 0.0
                return
            proc = self.processor
            changed = proc.process(indata[:, 0])
            if changed.shape[0] != frames or not np.all(np.isfinite(changed)):
                raise ValueError("DSP returned invalid audio")
            outdata[:] = changed[:, None]
            self.output_level = float(np.sqrt(np.mean(changed ** 2)))
        except Exception as exc:
            outdata.fill(0)
            self.output_level = 0.0
            self.error = f"Обработка остановлена: {exc}"

    def start(self, physical_mic_id: int, virtual_playback_id: int, params: VoiceParams, devices=None):
        with self._lock:
            self.stop()
            self.error = ""
            self.status = ""
            # The UI has already enumerated devices. Repeating PortAudio's
            # enumeration here can block the window for several seconds.
            devices = devices if devices is not None else query_audio_devices()
            ids = {d["id"]: d for d in devices}
            mic = ids[physical_mic_id]
            virtual = ids[virtual_playback_id]
            if not mic["inputs"]:
                raise ValueError("Выбранное устройство не записывает звук")
            if not virtual["outputs"] or not looks_virtual(virtual):
                raise ValueError("На выходе нужен виртуальный кабель (например, CABLE Input)")
            if is_multichannel_cable(virtual):
                raise ValueError("Выбери обычный CABLE Input, а не CABLE In 16ch")
            if physical_mic_id == virtual_playback_id:
                raise ValueError("Вход и выход не должны быть одним устройством")
            if mic["hostapi"] != virtual["hostapi"]:
                raise ValueError(
                    "Выбери микрофон и CABLE Input с одинаковым типом драйвера "
                    "(например, оба Windows WASAPI)."
                )
            last = None
            for rate in (48000, 44100):
                try:
                    sd.check_input_settings(device=physical_mic_id, channels=1, dtype="float32", samplerate=rate)
                    output_channels = min(2, virtual["outputs"])
                    sd.check_output_settings(device=virtual_playback_id, channels=output_channels, dtype="float32", samplerate=rate)
                    self.samplerate = rate
                    self.params = params
                    self.processor = VoiceProcessor(rate, params)
                    self.stream = sd.Stream(
                        device=(physical_mic_id, virtual_playback_id),
                        samplerate=rate,
                        blocksize=512,
                        channels=(1, output_channels),
                        dtype="float32",
                        latency=(0.075, 0.075),
                        callback=self._callback,
                    )
                    self.stream.start()
                    return
                except Exception as exc:
                    last = exc
                    if self.stream is not None:
                        self.stream.close()
                        self.stream = None
            self.processor = None
            raise RuntimeError(f"Не удалось открыть аудиоустройства: {last}")

    def stop(self):
        if self.stream is not None:
            stream = self.stream
            self.stream = None
            try:
                stream.stop()
            finally:
                stream.close()
        self.processor = None
        self.input_level = 0.0
        self.output_level = 0.0
