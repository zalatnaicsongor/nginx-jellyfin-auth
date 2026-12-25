#!/usr/bin/env python3
"""Package precisely the tested plugin DLL and pinned manifest, not server DLLs."""
from pathlib import Path
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "src/Jellyfin.Plugin.MediaAuthorization"
DLL = "Jellyfin.Plugin.MediaAuthorization.dll"
FOLDER = "Media Authorization_1.0.0.0"
NAME = "jellyfin-media-authorization-12.4.0.zip"


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    artifact = dist / NAME
    dll = PROJECT / "bin/Release/net10.0" / DLL
    manifest = PROJECT / "meta.json"
    assert dll.read_bytes()[:2] == b"MZ", "expected compiled DLL"
    metadata = json.loads(manifest.read_text())
    assert metadata["assemblies"] == [DLL] and metadata["targetAbi"] == "12.4.0.0"
    assert metadata["autoUpdate"] is False
    entries = {f"{FOLDER}/{DLL}": dll.read_bytes(), f"{FOLDER}/meta.json": manifest.read_bytes()}
    with zipfile.ZipFile(artifact, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, data in sorted(entries.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    with zipfile.ZipFile(artifact) as archive:
        assert archive.testzip() is None
        assert {n: archive.read(n) for n in archive.namelist()} == entries
    (dist / "SHA256SUMS").write_text(f"{sha256(artifact)}  {NAME}\n")
    print(f"Packaged {NAME}; DLL SHA-256 {sha256(dll)}")


if __name__ == "__main__":
    main()
