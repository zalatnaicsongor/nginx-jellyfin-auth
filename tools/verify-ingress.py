#!/usr/bin/env python3
"""Positive/negative canary for an owner-provided synthetic video. No credential logging."""
import argparse
import http.client
import os
import re
import secrets
import ssl
import sys
import uuid
from urllib.parse import urlsplit


def origin(raw, allow_loopback):
    u = urlsplit(raw)
    loopback = u.hostname in ("127.0.0.1", "::1", "localhost")
    if (u.scheme != "https" and not (allow_loopback and loopback and u.scheme == "http")
            or not u.hostname or u.username is not None or u.password is not None
            or u.query or u.fragment or not re.fullmatch(r"(?:/[A-Za-z0-9._~-]+)*/?", u.path)
            or any(part in (".", "..") for part in u.path.split("/"))):
        raise ValueError("use a fixed HTTPS origin (optional Jellyfin base path)")
    return u


def request(base, path, method, token=None):
    if base.scheme == "https":
        conn = http.client.HTTPSConnection(base.hostname, base.port or 443,
                                           context=ssl.create_default_context(), timeout=12)
    else:
        conn = http.client.HTTPConnection(base.hostname, base.port or 80, timeout=12)
    headers = {"Range": "bytes=0-127", "Accept-Encoding": "identity"}
    if token:
        headers["Authorization"] = f'MediaBrowser Token="{token}"'
    try:
        conn.request(method, base.path.rstrip("/") + path, headers=headers)
        result = conn.getresponse()
        # A redirect is a failure, never follow it with a bearer.
        data = result.read(129) if result.status == 206 and method == "GET" else b""
        return result.status, result.getheader("Content-Range", ""), data
    finally:
        conn.close()


def valid_range(response):
    status, content_range, data = response
    return status == 206 and bool(re.fullmatch(r"bytes 0-127/[0-9]+", content_range)) and len(data) == 128


def denied(response):
    status, content_range, _ = response
    return status in (401, 403) and not content_range


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="exact Jellyfin HTTPS URL, optional base path")
    parser.add_argument("--item", required=True, type=uuid.UUID, help="known owner-created silent MP4 canary item ID")
    parser.add_argument("--source", type=uuid.UUID, help="selected canary media-source ID if different")
    parser.add_argument("--allow-http-loopback", action="store_true", help="isolated local tests only")
    args = parser.parse_args()
    base = origin(args.url, args.allow_http_loopback)
    token = os.environ.get("JF_CANARY_TOKEN", "")
    if not re.fullmatch(r"[a-fA-F0-9]{32}", token):
        raise ValueError("JF_CANARY_TOKEN must be an actual current user token")
    item, source = args.item.hex, (args.source or args.item).hex
    path = f"/Videos/{item}/stream.mp4?Static=true&MediaSourceId={source}"
    # A positive test prevents a disabled/unavailable/tunnel-denied server from
    # incorrectly appearing secure. Never print the media ID, URL or bearer.
    if not valid_range(request(base, path, "GET", token)):
        raise AssertionError("current user could not read the known 128-byte canary range")
    if not denied(request(base, path, "GET")):
        raise AssertionError("anonymous canary GET not securely denied")
    if not denied(request(base, path, "HEAD")):
        raise AssertionError("anonymous canary HEAD not securely denied")
    if not denied(request(base, path, "GET", secrets.token_hex(16))):
        raise AssertionError("invalid canary bearer not securely denied")
    print("PASS known canary range with current user; anonymous GET/HEAD and invalid bearer denied")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Transport exceptions may contain a request URL; print no raw details.
        label = str(exc) if isinstance(exc, AssertionError) else type(exc).__name__
        print(f"FAIL ingress canary: {label}", file=sys.stderr)
        raise SystemExit(1) from None
