"""Temporarily route Windows default recording devices through VB-CABLE.

Only recording endpoints are changed. A small journal lets the next launch
repair defaults after an unclean exit. User changes made during a session win.
"""
from __future__ import annotations

import json

ROLES = (0, 1, 2)  # console, multimedia, communications
JOURNAL_KEY = "audio/default_capture_restore"


class WindowsAudioDefaults:
    def __init__(self):
        from pycaw.constants import EDataFlow, ERole
        from pycaw.pycaw import AudioUtilities

        self.capture_flow = EDataFlow.eCapture.value
        self.roles = (ERole.eConsole, ERole.eMultimedia, ERole.eCommunications)
        self.audio = AudioUtilities

    def current(self, role):
        try:
            endpoint = self.audio.GetDeviceEnumerator().GetDefaultAudioEndpoint(
                self.capture_flow, role
            )
            return endpoint.GetId()
        except OSError:
            return None

    def active_capture_devices(self):
        return self.audio.GetAllDevices(data_flow=self.capture_flow, device_state=1)

    def set(self, endpoint_id, role):
        self.audio.SetDefaultDevice(endpoint_id, roles=[self.roles[role]])


class DefaultCaptureSession:
    def __init__(self, settings, backend=None):
        self.settings = settings
        self.backend = backend if backend is not None else WindowsAudioDefaults()

    def _load(self):
        try:
            data = json.loads(str(self.settings.value(JOURNAL_KEY, "{}")))
            if not isinstance(data, dict) or not isinstance(data.get("cable"), str):
                return None
            if not isinstance(data.get("before"), dict):
                return None
            return data
        except (TypeError, ValueError):
            return None

    def _store(self, data):
        self.settings.setValue(JOURNAL_KEY, json.dumps(data) if data else "")
        self.settings.sync()

    def find_cable(self):
        candidates = [
            device for device in self.backend.active_capture_devices()
            if device.FriendlyName and "cable output" in device.FriendlyName.casefold()
        ]
        # Ambiguous installations must be resolved in the target application.
        return candidates[0].id if len(candidates) == 1 else None

    def _selected_physical(self, selected_name):
        if not selected_name:
            return None
        name = selected_name.casefold().strip()
        candidates = [
            device for device in self.backend.active_capture_devices()
            if device.FriendlyName
            and "cable output" not in device.FriendlyName.casefold()
            and (device.FriendlyName.casefold() == name
                 or device.FriendlyName.casefold().startswith(name))
        ]
        return candidates[0].id if len(candidates) == 1 else None

    def activate(self, selected_physical_name=None):
        if not self.restore():
            raise RuntimeError("Не удалось вернуть прежний микрофон Windows")
        cable = self.find_cable()
        if not cable:
            return False
        physical = self._selected_physical(selected_physical_name)
        before = {}
        for role in ROLES:
            current = self.backend.current(role)
            if current == cable and physical:
                # An older VEIL version asked users to make the cable their
                # permanent default. The selected real mic is the fallback.
                before[str(role)] = physical
            elif current and current != cable:
                before[str(role)] = current
        if not before:
            return True
        pending = {"cable": cable, "before": before}
        self._store(pending)  # journal before the first Windows change
        try:
            for key in before:
                role = int(key)
                if self.backend.current(role) == cable:
                    continue
                self.backend.set(cable, role)
                if self.backend.current(role) != cable:
                    raise RuntimeError("Windows не переключила микрофон на CABLE Output")
        except Exception:
            self.restore()
            raise
        return True

    def restore(self):
        pending = self._load()
        if not pending:
            self._store(None)
            return True
        cable = pending["cable"]
        active = {device.id for device in self.backend.active_capture_devices()}
        retry = {}
        for key, original in pending["before"].items():
            try:
                role = int(key)
                if role not in ROLES or original not in active:
                    continue
                if self.backend.current(role) != cable:
                    continue  # The user or another program changed this role.
                self.backend.set(original, role)
                if self.backend.current(role) == cable:
                    retry[key] = original
            except Exception:
                retry[key] = original
        self._store({"cable": cable, "before": retry} if retry else None)
        return not retry
