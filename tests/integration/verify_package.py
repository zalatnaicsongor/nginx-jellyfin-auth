#!/usr/bin/env python3
"""Check that the deployment ZIP stands alone, contains only its intended assets, and runs."""
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from support import require, run_safely


def main():
    repo = Path(__file__).resolve().parents[2]
    archive = repo / "dist" / "nginx-jellyfin-auth.zip"
    expected = {
        "nginx/DEPLOYMENT_EXAMPLE.md",
        "nginx/cloudflared.example.yml",
        "nginx/generated/gateway.min.js",
        "nginx/render.py",
        "nginx/templates/nginx.conf",
        "SECURITY.md",
        "THREAT_MODEL.md",
    }
    with tempfile.TemporaryDirectory(prefix="jfg-deploy-package-") as d, ZipFile(archive) as z:
        names = z.namelist()
        require(set(names) == expected and len(names) == len(expected),
                "deployment archive contains unexpected or duplicate files")
        require(names == sorted(names), "archive entries must be deterministically ordered")
        for entry in z.infolist():
            require(entry.date_time == (1980, 1, 1, 0, 0, 0),
                    "archive timestamp must be reproducible")
            mode = entry.external_attr >> 16
            require(stat.S_ISREG(mode), "deployment archive must contain only regular files")
            require(z.read(entry) == (repo / entry.filename).read_bytes(),
                    "packaged bytes differ from generated deployment inputs")
        unpack = Path(d)
        # Exact pre-checked paths and only regular files allowed above.
        z.extractall(unpack)
        # Borrow the test harness only; no readable gateway sources, Node, package.json,
        # site configuration or build-time code is copied into the extracted deployment.
        testdir = unpack / "tests" / "integration"
        testdir.mkdir(parents=True)
        for name in ("identity_passthrough.py", "support.py"):
            shutil.copyfile(repo / "tests" / "integration" / name, testdir / name)
        require(not (unpack / "nginx" / "gateway.js").exists()
                and not (unpack / "package.json").exists(), "artifact must be standalone")
        subprocess.run([sys.executable, str(testdir / "identity_passthrough.py")],
                       check=True, env=os.environ.copy())
    print("PASS standalone deployment ZIP SHA-256 "
          + hashlib.sha256(archive.read_bytes()).hexdigest()
          + f"; {archive.stat().st_size} bytes", flush=True)


if __name__ == "__main__":
    run_safely(main)
