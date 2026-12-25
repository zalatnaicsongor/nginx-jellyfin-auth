#!/usr/bin/env python3
"""Prove the disposable renderer actually installed the single bundled artifact."""
import hashlib
import os
from pathlib import Path
from support import load, require, run_safely


def main():
    root, _ = load()
    runtime = Path(os.environ["JF_GATEWAY_RUNTIME"]).resolve()
    require(runtime.is_relative_to(root) and runtime.name.startswith("gateway."),
            "verification must use only a disposable rendered gateway")
    repo = Path(__file__).resolve().parents[2]
    bundle = repo / "nginx" / "generated" / "gateway.min.js"
    deployed = runtime / "gateway.js"
    expected = bundle.read_bytes()
    require(bool(expected) and deployed.read_bytes() == expected,
            "rendered gateway is not byte-identical to shipped minified artifact")
    require((runtime / "settings.js").is_file(), "private runtime settings remain separate")
    require(not any((runtime / name).exists() for name in ("request.js", "routes.js", "identity.js", "json.js", "session.js")),
            "production renderer should not depend on readable source modules")
    config = (runtime / "nginx.conf").read_text()
    require(any("js_import" in line and "gateway.js" in line for line in config.splitlines()),
            "NGINX rendered config must import the deployed artifact")
    print("PASS deployed module is exactly the bundled artifact; SHA-256 "
          + hashlib.sha256(expected).hexdigest() + f"; {len(expected)} bytes", flush=True)


if __name__ == "__main__":
    run_safely(main)
