#!/usr/bin/env python3
"""Render an isolated, exact-host NGINX+njs gateway configuration; never install/reload it.
Use official ABI-matched NGINX/njs and a reviewed immutable client asset tree.
"""

import argparse
import ipaddress
import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import SplitResult, urlsplit

BASE = Path(__file__).resolve().parent
SAFE_HEADERS = """add_header Cache-Control "private, no-store" always;
            add_header Referrer-Policy "no-referrer" always;
            add_header X-Content-Type-Options nosniff always;"""


@dataclass(frozen=True)
class Site:
    upstream: SplitResult
    upstream_host: str
    public_host: str
    authority: str
    scheme: str
    external_port: int
    tls: bool
    tunnel: bool
    peers: list[str]


def quote_config(s):
    s = str(s)
    if any(c in s for c in ("\x00", "\n", "\r", '"', "\\", "$", ";")):
        raise ValueError("unsafe config string")
    return '"' + s + '"'


def local_address(s):
    host, sep, port = s.rpartition(":")
    try:
        ip = ipaddress.IPv4Address(host)
        p = int(port)
        if (
            not (ip.is_loopback or ip.is_private)
            or ip.is_unspecified
            or not 1 <= p <= 65535
        ):
            raise ValueError()
    except ValueError:
        raise ValueError("listen must be an explicit private/loopback IPv4:port")
    return str(ip), p


def static_files(root, prefix):
    root = root.resolve(strict=True)
    if not root.is_dir() or not (root / "index.html").is_file():
        raise ValueError(
            f"{prefix}: expected extracted distribution root containing index.html"
        )
    paths = []
    for f in root.rglob("*"):
        if f.is_symlink():
            raise ValueError(f"{prefix}: symlink is not a trusted package file")
        if not f.is_file():
            continue
        rel = f.relative_to(root)
        if any(s.startswith(".") for s in rel.parts):
            continue
        if any(c in str(rel) for c in ("\n", "\r", "\x00", "\\", "%")):
            raise ValueError("ambiguous asset name")
        paths.append(prefix + rel.as_posix())
    if not paths:
        raise ValueError("empty asset tree")
    # Only the mount's own index; no API/SPA or parent path fallthrough.
    return root, sorted(paths)


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--origin",
        required=True,
        help="fixed private Jellyfin http(s)://IPv4:port, no path",
    )
    p.add_argument("--listen", required=True, help="explicit private IPv4:port")
    p.add_argument(
        "--runtime", type=Path, required=True, help="private writable runtime dir"
    )
    p.add_argument("--module", type=Path, required=True)
    p.add_argument("--tls-cert", type=Path)
    p.add_argument("--tls-key", type=Path)
    p.add_argument("--origin-ca", type=Path)
    p.add_argument(
        "--public-host", help="exact external hostname; omit for loopback tests"
    )
    p.add_argument(
        "--trusted-proxy",
        action="append",
        default=[],
        help="fixed cloudflared peer CIDR (repeat). Trust CF-Connecting-IP only from these peers.",
    )
    p.add_argument("--web-root", type=Path)
    p.add_argument("--litefin-root", type=Path)
    p.add_argument("--moonfin-root", type=Path)
    p.add_argument("--no-browser-cookies", action="store_true")
    p.add_argument("--cookie-ttl-seconds", type=int, default=900)
    p.add_argument(
        "--max-body-mib",
        type=int,
        default=32,
        help="ordinary native API upload body cap (default 32 MiB)",
    )
    return p.parse_args()


def validate_site(args):
    host, port = local_address(args.listen)
    listen_is_loopback = ipaddress.ip_address(host).is_loopback
    upstream = urlsplit(args.origin)
    if (
        upstream.scheme not in ("http", "https")
        or upstream.path
        or upstream.fragment
        or upstream.query
        or upstream.username
        or upstream.password
    ):
        raise ValueError("origin must be fixed private http(s)://IPv4:port")
    upstream_host, upstream_port = local_address(upstream.netloc)
    if args.origin != f"{upstream.scheme}://{upstream_host}:{upstream_port}":
        raise ValueError("origin must be canonical")
    if args.origin == f"{upstream.scheme}://{host}:{port}":
        raise ValueError("gateway cannot proxy itself")
    tls = bool(args.tls_cert and args.tls_key)
    if bool(args.tls_cert) != bool(args.tls_key):
        raise ValueError("both origin listener cert and key are required")
    tunnel = args.public_host is not None
    if not listen_is_loopback and not tunnel:
        raise ValueError(
            "non-loopback requires an explicit public hostname and trusted peer"
        )
    if tunnel:
        if (
            not re.fullmatch(
                r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?", args.public_host
            )
            or ".." in args.public_host
        ):
            raise ValueError("public hostname must be a canonical lowercase hostname")
        if not tls or not args.trusted_proxy:
            raise ValueError(
                "public hostname requires TLS and explicit cloudflared peer CIDR(s)"
            )
    if not 1 <= args.cookie_ttl_seconds <= 3600:
        raise ValueError("TTL outside bounded profile")
    if not 1 <= args.max_body_mib <= 1024:
        raise ValueError("body limit must be 1..1024 MiB")
    if upstream.scheme == "https" and args.origin_ca is None:
        raise ValueError("explicit trusted Jellyfin origin CA required for https")
    if args.trusted_proxy and not tunnel:
        raise ValueError("trusted proxy configured only for explicit public hostname")
    for peer in args.trusted_proxy:
        net = ipaddress.ip_network(peer)
        if net.version != 4 or net.prefixlen != 32:
            raise ValueError(
                "tunnel profile requires each cloudflared peer as an exact IPv4 /32"
            )
    peers = args.trusted_proxy or ["127.0.0.1/32"]
    # Under a tunnel, NGINX serves origin HTTPS even if its port differs from the public 443.
    public_host = args.public_host or host
    authority = public_host if tunnel else f"{host}:{port}"
    scheme = "https" if tls else "http"
    return Site(
        upstream=upstream,
        upstream_host=upstream_host,
        public_host=public_host,
        authority=authority,
        scheme=scheme,
        external_port=443 if tunnel else port,
        tls=tls,
        tunnel=tunnel,
        peers=peers,
    )


def prepare_runtime(directory):
    if directory.is_symlink():
        raise ValueError("runtime dir must not be a symlink")
    runtime = directory.resolve()
    if runtime.exists():
        if not runtime.is_dir() or any(runtime.iterdir()):
            raise ValueError(
                "runtime must be a fresh empty private directory; refusing overwrite"
            )
        info = runtime.stat()
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError(
                "existing runtime directory must be owned by this user and mode 0700"
            )
    else:
        runtime.mkdir(mode=0o700, parents=True, exist_ok=False)
    return runtime


def install_gateway(runtime, bundle):
    # Exclusive destination; never replace existing files or follow output symlinks.
    with bundle.open("rb") as src, (runtime / "gateway.js").open("xb") as dst:
        shutil.copyfileobj(src, dst)


def write_assets(args, runtime):
    mounts = []
    for root, prefix in (
        (args.web_root, "/web/"),
        (args.litefin_root, "/litefin/"),
        (args.moonfin_root, "/Moonfin/Web/"),
    ):
        if root:
            absroot, paths = static_files(root, prefix)
            mounts.append((absroot, prefix, paths))
    # Generate exact immutable public assets, not proxy path-prefix exemptions.
    # A non-manifest path (including a genuine dynamic plugin API) reaches the
    # globally authenticated proxy; it never becomes a public upstream fallback.
    mounts_conf = []
    for root, prefix, paths in mounts:
        extra = ""
        if prefix == "/litefin/":
            extra = "add_header Cross-Origin-Opener-Policy same-origin always; add_header Cross-Origin-Embedder-Policy credentialless always;"
        name = "static-litefin.conf" if extra else "static-client.conf"
        common = runtime / name
        if not common.exists():
            with common.open("x") as out:
                out.write(
                    "js_access gateway.staticAccess; disable_symlinks on; "
                    + SAFE_HEADERS
                    + " "
                    + extra
                    + "\n"
                )
        mounts_conf.append(
            f"        location = {prefix.rstrip('/')} {{ return 308 {prefix}; }}"
        )
        mounts_conf.append(
            f"        location = {prefix} {{ return 302 {prefix}index.html; }}"
        )
        for path in paths:
            src = root / path[len(prefix) :]
            mounts_conf.append(
                f"        location = {quote_config(path)} {{ alias {quote_config(src)}; include {quote_config(common)}; }}"
            )
    with (runtime / "public-assets.conf").open("x") as out:
        out.write("\n".join(mounts_conf) + "\n")


def write_settings(args, site, runtime):
    settings = {
        "origin": args.origin,
        "host": site.public_host,
        "authority": site.authority,
        "publicOrigin": f"{site.scheme}://{site.authority}",
        "externalScheme": site.scheme,
        "externalPort": site.external_port,
        "trustedProxy": site.tunnel,
        "metadataCap": 524288,
        "cookies": not args.no_browser_cookies,
        "cookieTTL": args.cookie_ttl_seconds,
    }
    with (runtime / "settings.js").open("x") as out:
        out.write(
            "export default "
            + json.dumps(settings, ensure_ascii=True, separators=(",", ":"))
            + ";\n"
        )


def write_config(args, site, runtime):
    module = args.module.resolve(strict=True)
    realip = ""
    if site.tunnel:
        realip = (
            "\n".join(f"    set_real_ip_from {peer};" for peer in site.peers)
            + "\n    real_ip_header CF-Connecting-IP;\n    real_ip_recursive off;"
        )
    geo = "\n".join(f"        {peer} 1;" for peer in site.peers)
    tls_server = ""
    if site.tls:
        tls_server = (
            f"\n        ssl_certificate {quote_config(args.tls_cert.resolve(strict=True))};"
            f"\n        ssl_certificate_key {quote_config(args.tls_key.resolve(strict=True))};"
            "\n        ssl_protocols TLSv1.2 TLSv1.3;"
        )
    upstream_tls = ""
    if site.upstream.scheme == "https":
        ca = quote_config(args.origin_ca.resolve(strict=True))
        upstream_tls = (
            f"\n    js_fetch_trusted_certificate {ca};"
            "\n    js_fetch_verify on;"
            "\n    proxy_ssl_verify on;"
            f"\n    proxy_ssl_trusted_certificate {ca};"
            f"\n    proxy_ssl_name {site.upstream_host};"
            "\n    proxy_ssl_server_name on;"
        )
    root_location = (
        "location = / { return 302 /web/; }"
        if args.web_root
        else "location = / { return 404; }"
    )
    temp_paths = "\n".join(
        f"    {name}_temp_path {quote_config(runtime / name)};"
        for name in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi")
    )
    # No forwarded client headers by default. Metadata headers use same trusted address
    # as ngx.fetch, and direct origin must trust this gateway peer for IP policy.
    fields = {
        "module": quote_config(module),
        "pid": quote_config(runtime / "nginx.pid"),
        "access_log": quote_config(runtime / "access.log"),
        "max_body_mib": args.max_body_mib,
        "gateway_js": quote_config(runtime / "gateway.js"),
        "cookie_ttl": args.cookie_ttl_seconds,
        "temp_paths": temp_paths,
        "realip": realip,
        "geo": geo,
        "origin_authority": site.upstream.netloc,
        "upstream_tls": upstream_tls,
        "listen": args.listen + (" ssl" if site.tls else ""),
        "tls_server": tls_server,
        "public_host": site.public_host,
        "root_location": root_location,
        "public_assets": quote_config(runtime / "public-assets.conf"),
        "origin_scheme": site.upstream.scheme,
        "authority": site.authority,
        "scheme": site.scheme,
        "external_port": site.external_port,
        "safe_headers": SAFE_HEADERS,
    }
    # Substitute only named placeholders in the trusted template, exactly once.
    # No shell expansion, recursive interpolation or rewriting of NGINX variables.
    template = (BASE / "templates" / "nginx.conf").read_text(encoding="utf-8")
    config = re.sub(r"@([a-z_]+)@", lambda m: str(fields[m[1]]), template)
    with (runtime / "nginx.conf").open("x") as out:
        out.write(config)


def main():
    args = parse_args()
    site = validate_site(args)
    bundle = BASE / "generated" / "gateway.min.js"
    if not bundle.is_file():
        raise SystemExit(
            "Missing gateway bundle. Use the deployment ZIP or run npm ci && npm run build."
        )
    runtime = prepare_runtime(args.runtime)
    install_gateway(runtime, bundle)
    write_assets(args, runtime)
    write_settings(args, site, runtime)
    write_config(args, site, runtime)
    print(runtime / "nginx.conf")


if __name__ == "__main__":
    main()
