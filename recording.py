"""Write explicitly requested processed audio to a chosen folder.

The PortAudio callback only enqueues short copies. Disk I/O happens on a
separate thread. Original microphone samples are never sent to this writer.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import queue
import threading
import wave

import numpy as np


class WaveRecorder:
    def __init__(self, folder: str | Path, samplerate: int):
        self.folder = Path(folder).expanduser().resolve()
        if not self.folder.is_dir():
            raise ValueError("Папка для записи не существует")
        self.samplerate = int(samplerate)
        self.path = self._unique_path()
        self._queue: queue.Queue[np.ndarray | None] = queue.Queue(maxsize=128)
        self._thread: threading.Thread | None = None
        self.error = ""
        self.dropped_blocks = 0

    def _unique_path(self) -> Path:
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        for suffix in range(1000):
            name = f"VEIL_{stamp}{f'_{suffix:03d}' if suffix else ''}.wav"
            path = self.folder / name
            if not path.exists():
                return path
        raise FileExistsError("Не удалось выбрать имя файла записи")

    def start(self):
        if self._thread is not None:
            raise RuntimeError("Запись уже идёт")
        self._thread = threading.Thread(target=self._write, name="veil-wave-writer", daemon=True)
        self._thread.start()
        return self.path

    def push(self, processed: np.ndarray):
        if self._thread is None or self.error:
            return
        try:
            self._queue.put_nowait(np.asarray(processed, dtype=np.float32).copy())
        except queue.Full:
            self.dropped_blocks += 1

    def stop(self):
        if self._thread is None:
            return self.path
        self._queue.put(None, timeout=5)
        self._thread.join(timeout=10)
        if self._thread.is_alive():
            raise TimeoutError("Запись не успела завершиться")
        self._thread = None
        if self.error:
            raise OSError(self.error)
        return self.path

    def _write(self):
        try:
            with self.path.open("xb") as file, wave.open(file, "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(self.samplerate)
                while True:
                    block = self._queue.get()
                    if block is None:
                        break
                    pcm = (np.clip(block, -1, 1) * 32767).astype("<i2")
                    output.writeframes(pcm.tobytes())
        except Exception as exc:
            self.error = f"Не удалось записать WAV: {exc}"
