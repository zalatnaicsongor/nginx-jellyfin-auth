"""Produce a byte-reproducible, site-independent deployment ZIP (no Node runtime)."""

from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
# Use stored entries: no dependency on the builder's zlib version.
FILES = (
    "nginx/DEPLOYMENT_EXAMPLE.md",
    "nginx/cloudflared.example.yml",
    "nginx/generated/gateway.min.js",
    "nginx/render.py",
    "nginx/templates/nginx.conf",
    "SECURITY.md",
    "THREAT_MODEL.md",
)

if __name__ == "__main__":
    archive = ROOT / "dist/nginx-jellyfin-auth.zip"
    archive.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive, "w", compression=ZIP_STORED) as target:
        for name in sorted(FILES):
            entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3  # Unix
            entry.external_attr = 0o100644 << 16
            target.writestr(entry, (ROOT / name).read_bytes())
    print(archive.relative_to(ROOT))
