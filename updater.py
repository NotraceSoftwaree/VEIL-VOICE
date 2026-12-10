"""GitHub Releases updater for installed Windows builds of VEIL VOICE."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import urllib.request

OWNER = "NotraceSoftwaree"
REPO = "VEIL-VOICE"
RELEASE_API = f"https://api.github.com/repos/{OWNER}/{REPO}/releases/latest"
MAX_INSTALLER_BYTES = 300 * 1024 * 1024


@dataclass(frozen=True)
class Release:
    version: str
    notes: str
    url: str
    size: int
    sha256: str


def version_tuple(value: str) -> tuple[int, int, int]:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", value)
    if not match:
        raise ValueError("Некорректный номер версии обновления")
    return tuple(int(part) for part in match.groups())


def parse_release(data: dict, current_version: str) -> Release | None:
    if data.get("draft") or data.get("prerelease"):
        return None
    tag = data.get("tag_name", "")
    try:
        if version_tuple(tag) <= version_tuple(current_version):
            return None
    except (TypeError, ValueError):
        return None
    version = tag.removeprefix("v")
    filename = f"VEIL_VOICE_Setup_v{version}.exe"
    expected_url = f"https://github.com/{OWNER}/{REPO}/releases/download/{tag}/{filename}"
    assets = [asset for asset in data.get("assets", []) if asset.get("name") == filename]
    if len(assets) != 1:
        return None
    asset = assets[0]
    digest = asset.get("digest", "")
    size = asset.get("size")
    if (asset.get("state") != "uploaded" or asset.get("browser_download_url") != expected_url
            or not isinstance(size, int) or not 0 < size <= MAX_INSTALLER_BYTES
            or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest)):
        return None
    return Release(version, str(data.get("body") or "")[:2000], expected_url,
                   size, digest.split(":", 1)[1].lower())


def check_for_update(current_version: str) -> Release | None:
    request = urllib.request.Request(RELEASE_API, headers={
        "User-Agent": f"VEIL-VOICE/{current_version}",
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(request, timeout=15) as response:
        data = json.load(response)
    if not isinstance(data, dict):
        raise ValueError("Некорректный ответ сервера обновлений")
    return parse_release(data, current_version)


def download_installer(release: Release, progress=None) -> Path:
    """Download to a private temp file, verify size/hash, then publish atomically."""
    target_dir = Path(os.environ["LOCALAPPDATA"]) / "VEIL_VOICE" / "updates"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"VEIL_VOICE_Setup_v{release.version}.exe"
    if target.is_file() and _verified(target, release):
        return target
    descriptor, temp_name = tempfile.mkstemp(prefix="veil-update-", suffix=".part", dir=target_dir)
    temp = Path(temp_name)
    total = 0
    digest = hashlib.sha256()
    try:
        request = urllib.request.Request(release.url, headers={"User-Agent": "VEIL-VOICE-Updater"})
        with os.fdopen(descriptor, "wb") as output, urllib.request.urlopen(request, timeout=30) as response:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > release.size or total > MAX_INSTALLER_BYTES:
                    raise ValueError("Размер обновления превышает ожидаемый")
                output.write(chunk)
                digest.update(chunk)
                if progress:
                    progress(total, release.size)
        if total != release.size or digest.hexdigest() != release.sha256:
            raise ValueError("Контрольная сумма обновления не совпадает")
        os.replace(temp, target)
        return target
    finally:
        temp.unlink(missing_ok=True)


def _verified(path: Path, release: Release) -> bool:
    if path.stat().st_size != release.size:
        return False
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == release.sha256
