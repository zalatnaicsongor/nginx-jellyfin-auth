"""Small loopback-only client. Never output a request URI, credentials or response body."""
import http.client
import json
import os
import ssl
import time
from pathlib import Path
from urllib.parse import urlsplit


def require(condition, label):
    if not condition:
        raise AssertionError(label)


def loopback(url):
    u = urlsplit(url)
    require(u.scheme in ("http", "https") and u.hostname == "127.0.0.1" and u.port is not None
            and u.username is None and u.password is None and u.path in ("", "/")
            and not u.query and not u.fragment, "expected local ephemeral fixture URL")
    return u


def load():
    root = Path(os.environ["JF_TEST_ROOT"]).resolve()
    f = Path(os.environ["JF_FIXTURE"]).resolve()
    require(root.name.startswith("jfg-instance.") and f == root / "accounts.json",
            "expected ephemeral Jellyfin fixture")
    require((f.stat().st_mode & 0o077) == 0, "private fixture file permissions")
    fixture = json.loads(f.read_text())
    require(fixture["origin"] == os.environ["JF_ORIGIN"], "fixture origin mismatch")
    loopback(fixture["origin"])
    return root, fixture


class Headers(dict):
    """Case-insensitive response fields with all duplicate values preserved for tests."""
    def __init__(self, pairs):
        self.pairs = tuple((k.lower(), v) for k,v in pairs)
        super().__init__(self.pairs)

    def getall(self, field):
        return [v for k,v in self.pairs if k==field.lower()]


def request(url, path, headers=None, method="GET", body=None, max_bytes=40 << 20, timeout=15):
    """No redirects, proxy env, persistent cookies or external hosts."""
    u = loopback(url)
    require(path.startswith("/") and not path.startswith("//"), "expected origin-relative path")
    c = (http.client.HTTPSConnection(u.hostname, u.port, timeout=timeout,
         context=ssl.create_default_context(cafile=os.environ.get("JF_GATEWAY_CA")))
         if u.scheme == "https" else http.client.HTTPConnection(u.hostname, u.port, timeout=timeout))
    try:
        start = time.perf_counter_ns()
        c.request(method, path, headers=headers or {}, body=body)
        res = c.getresponse()
        # First octet of response body (or response headers for HEAD/empty).
        first = res.read(1)
        first_ms = (time.perf_counter_ns() - start) / 1e6
        data = first + res.read(max_bytes + 1 - len(first))
        require(len(data) <= max_bytes, "response larger than fixture bound")
        return (res.status, Headers(res.getheaders()), data, first_ms,
                (time.perf_counter_ns() - start) / 1e6)
    finally:
        c.close()


def auth(account):
    return {"Authorization": 'MediaBrowser Client="GatewayQA", Device="Fixture", DeviceId="qa", Version="1", Token="' +
            account["token"] + '"'}


def stream(item):
    return "/Videos/" + item["id"] + "/stream.mp4?Static=true&MediaSourceId=" + item["id"]


def run_safely(main):
    try:
        main()
    except Exception as exc:
        # urllib/http exceptions may contain credentials. Only our own constant assertion labels are safe.
        label = str(exc) if isinstance(exc, AssertionError) else type(exc).__name__
        print("FAIL " + label, flush=True)
        raise SystemExit(1) from None
