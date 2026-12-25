#!/usr/bin/env python3
"""Start a disposable compiled Caddy listener; no external traffic or real key material."""
import contextlib
import json
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit


def require(condition, label):
    if not condition:
        raise AssertionError(label)


def private_path(p):
    p = Path(p).resolve()
    require(p.exists(), "missing fixture path")
    return p


def local_origin(origin):
    u = urlsplit(origin)
    require(u.scheme == "http" and u.hostname == "127.0.0.1"
            and u.port and u.username is None and u.password is None
            and u.path in ("", "/") and not u.query and not u.fragment,
            "only disposable exact loopback origin")
    return origin.rstrip("/")


def reserve_ports(n):
    with contextlib.ExitStack() as stack:
        sockets = [stack.enter_context(socket.socket()) for _ in range(n)]
        for sock in sockets:
            sock.bind(("127.0.0.1", 0))
        return [sock.getsockname()[1] for sock in sockets]


def certificates(root, hostname="localhost"):
    """Generate an ephemeral CA and leaf valid for loopback and optional synthetic hostname."""
    root = Path(root)
    require(re.fullmatch(r"[a-zA-Z0-9.-]+",hostname) is not None, "invalid test host")
    ca = root / "qa-ca.crt"
    ca_key = root / "qa-ca.key"
    leaf = root / "qa-leaf.crt"
    leaf_key = root / "qa-leaf.key"
    csr = root / "qa-leaf.csr"
    ext = root / "leaf.ext"
    def openssl(*args):
        subprocess.run(["openssl",*args],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    openssl("req","-x509","-newkey","rsa:2048","-nodes","-days","1","-sha256","-subj",
            "/CN=Ephemeral Jellyfin QA CA","-addext","basicConstraints=critical,CA:TRUE,pathlen:0",
            "-addext","keyUsage=critical,keyCertSign,cRLSign","-keyout",str(ca_key),"-out",str(ca))
    openssl("req","-new","-newkey","rsa:2048","-nodes","-subj","/CN="+hostname,
            "-keyout",str(leaf_key),"-out",str(csr))
    ext.write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
                   "extendedKeyUsage=serverAuth\nsubjectAltName=IP:127.0.0.1,DNS:"+hostname+"\n")
    openssl("x509","-req","-in",str(csr),"-CA",str(ca),"-CAkey",str(ca_key),
            "-CAcreateserial","-days","1","-sha256","-extfile",str(ext),"-out",str(leaf))
    return ca,leaf,leaf_key


def browser_trust(root, ca, environment):
    """Import the ephemeral CA into a completely new browser account's NSS stores only."""
    home = Path(root) / "qa-browser-home"
    data = home / ".local" / "share"
    environment.update(HOME=str(home),XDG_DATA_HOME=str(data))
    for db in (home/".pki"/"nssdb",data/"pki"/"nssdb"):
        db.mkdir(parents=True,mode=0o700)
        subprocess.run(["certutil","-N","--empty-password","-d",f"sql:{db}"],check=True,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        subprocess.run(["certutil","-A","-d",f"sql:{db}","-n","Ephemeral Jellyfin QA CA",
                        "-t","C,,","-i",str(ca)],check=True,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


def compiled_binary():
    repo = Path(__file__).resolve().parents[2]
    p = Path(os.environ.get("JF_CADDY_BIN", repo/"caddy"/"bin"/"caddy")).resolve(strict=True)
    require(p.is_file() and os.access(p,os.X_OK),"compiled Caddy binary not present")
    return p


class CaddySite:
    """One loopback-only process, validated Caddyfile, private state and captured logs."""
    def __init__(self, runtime, upstream, certs, port, *, site_host="127.0.0.1",
                 public_origin=None, web_root=None, moonfin_root=None, litefin_root=None,
                 cookie_ttl=900, trusted_peer=False, baseline=False):
        self.runtime=Path(runtime).resolve()
        require(not self.runtime.exists(),"Caddy fixture runtime must be new")
        self.runtime.mkdir(mode=0o700)
        for directory in ("home","data","config"):
            (self.runtime/directory).mkdir(mode=0o700)
        self.port=port
        self.site_host=site_host
        self.ca, cert, key=map(private_path,certs)
        self.url=f"https://127.0.0.1:{port}"
        origin=local_origin(upstream)
        require(re.fullmatch(r"[a-zA-Z0-9.-]+",site_host) is not None,"invalid fixture site host")
        self.bin=compiled_binary()
        self.environment={**os.environ,"HOME":str(self.runtime/"home"),
                          "XDG_DATA_HOME":str(self.runtime/"data"),"XDG_CONFIG_HOME":str(self.runtime/"config")}
        # Never pass actual browser profile or environment proxy settings to the server.
        self.environment.update(HTTP_PROXY="",HTTPS_PROXY="",ALL_PROXY="",http_proxy="",https_proxy="",all_proxy="",NO_PROXY="127.0.0.1",no_proxy="127.0.0.1")
        q=lambda x:json.dumps(str(x))
        require(isinstance(cookie_ttl,int) and 0<=cookie_ttl<=3600,"invalid cookie TTL")
        if baseline:
            handler=f"reverse_proxy {origin}"
        else:
            pub=public_origin or self.url
            pu=urlsplit(pub)
            require(pu.scheme=="https" and pu.hostname==site_host and not pu.path and not pu.query and not pu.fragment and pu.username is None,
                    "invalid synthetic public authority")
            lines=[f"jellyfin_gate {origin} {{",f"public_origin {pub}",f"cookie_ttl {cookie_ttl}"]
            for name, value in (("web_root",web_root),("moonfin_root",moonfin_root),("litefin_root",litefin_root)):
                if value is not None:
                    root=private_path(value)
                    require(root.is_dir() and (root/"index.html").is_file(),"invalid browser asset root")
                    lines.append(f"{name} {q(root)}")
            if trusted_peer:
                lines.append("trusted_peer 127.0.0.1")
            lines.append("}")
            handler="\n".join(lines)
        config = f"""{{
    admin off
    auto_https disable_redirects
    log {{
        output discard
    }}
    servers {{
        protocols h1 h2
    }}
}}
https://{site_host}:{port} {{
    bind 127.0.0.1
    tls {q(cert)} {q(key)}
    route {{
        {handler}
    }}
}}
"""
        self.config=self.runtime/"Caddyfile"
        self.config.write_text(config)
        self.proc=None

    def start(self):
        with (self.runtime/"validate.log").open("wb") as out:
            ret=subprocess.run([str(self.bin),"validate","--config",str(self.config),"--adapter","caddyfile"],
                               env=self.environment,stdout=out,stderr=out)
            if ret.returncode!=0:
                # Validation occurs before any authenticated traffic; diagnostic is bounded.
                raise AssertionError("Caddy fixture config validation failed; inspect private validate.log")
        self.log=(self.runtime/"stderr").open("wb")
        self.proc=subprocess.Popen([str(self.bin),"run","--config",str(self.config),"--adapter","caddyfile"],
                                   env=self.environment,stdout=self.log,stderr=self.log)
        try:
            for _ in range(120):
                require(self.proc.poll() is None,"Caddy fixture exited")
                try:
                    with socket.create_connection(("127.0.0.1",self.port),.2) as raw:
                        with ssl.create_default_context(cafile=self.ca).wrap_socket(raw,server_hostname=self.site_host):
                            break
                except (OSError,ssl.SSLError):
                    time.sleep(.05)
            else:
                raise AssertionError("Caddy fixture did not present trusted TLS")
        except Exception:
            self.stop()
            raise
        self.pidfile=self.runtime/"fixture-observed.pid"
        self.pidfile.write_text(str(self.proc.pid)+"\n")
        return self

    def stop(self):
        if self.proc is not None:
            if self.proc.poll() is None:
                self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
            self.log.close()
            self.proc=None

    def __enter__(self):
        return self.start()

    def __exit__(self,exc_type,exc,traceback):
        self.stop()


def main(argv):
    repo=Path(__file__).resolve().parents[2]
    sys.path.insert(0,str(repo/"tests"/"integration"))
    from support import load
    root,fixture=load()
    require(bool(argv),"fixture command required")
    base_port,gate_port=reserve_ports(2)
    certs=certificates(root)
    upstream=os.environ.get("JF_TEST_DECISION_FIXTURE_ORIGIN",fixture["origin"])
    with CaddySite(root/("plain."+str(base_port)),upstream,certs,base_port,baseline=True) as base, \
         CaddySite(root/("gateway."+str(gate_port)),upstream,certs,gate_port,
                   web_root=Path(os.environ["JF_DISTRIBUTION"])/"jellyfin-web",
                   moonfin_root=os.getenv("JF_MOONFIN_ROOT"),litefin_root=os.getenv("JF_LITEFIN_ROOT"),
                   cookie_ttl=int(os.getenv("JF_TEST_COOKIE_TTL","900"))) as gate:
        env={**os.environ,
             "PYTHONDONTWRITEBYTECODE":"1","JF_TEST_IMPLEMENTATION":"caddy",
             "JF_BASELINE":base.url,"JF_GATEWAY":gate.url,"JF_BROWSER_ORIGIN":gate.url,
             "JF_GATEWAY_CA":str(gate.ca),"JF_GATEWAY_RUNTIME":str(gate.runtime),
             "JF_BASELINE_PID_FILE":str(base.pidfile),"JF_GATEWAY_PID_FILE":str(gate.pidfile),
             # Legacy environment labels retained for the portable benchmark helper only.
             "JF_BASELINE_NGINX_PID_FILE":str(base.pidfile),"JF_GATEWAY_NGINX_PID_FILE":str(gate.pidfile)}
        if os.getenv("JF_TEST_BROWSER_TRUST")=="1":
            browser_trust(root,gate.ca,env)
        print("Compiled Caddy fixture ready on verified localhost TLS; plain Caddy baseline and gated Caddy site.",flush=True)
        return subprocess.run(argv,env=env).returncode


if __name__=="__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except Exception as exc:
        # Never print a request URL, response body or credential-bearing raw exception.
        print("FAIL Caddy fixture: "+(str(exc) if isinstance(exc, AssertionError) else type(exc).__name__),file=sys.stderr)
        raise SystemExit(1) from None
