#!/usr/bin/env python3
"""Render an isolated, exact-host NGINX+njs gateway configuration; never install/reload it.
Use official ABI-matched NGINX/njs and a reviewed immutable client asset tree.
"""
import argparse, ipaddress, json, os, re, shutil
from pathlib import Path
from urllib.parse import urlsplit

def q(s):
    s=str(s)
    if any(c in s for c in ('\x00','\n','\r','"','\\','$',';')): raise ValueError('unsafe config string')
    return '"'+s+'"'

def local_address(s):
    host, sep, port=s.rpartition(':')
    try:
        ip=ipaddress.IPv4Address(host); p=int(port)
        if not (ip.is_loopback or ip.is_private) or ip.is_unspecified or not 1<=p<=65535: raise ValueError()
    except ValueError: raise ValueError('listen must be an explicit private/loopback IPv4:port')
    return str(ip),p

def static_files(root,prefix):
    root=root.resolve(strict=True)
    if not root.is_dir() or not (root/'index.html').is_file(): raise ValueError(f'{prefix}: expected extracted distribution root containing index.html')
    paths=[]
    for f in root.rglob('*'):
        if f.is_symlink(): raise ValueError(f'{prefix}: symlink is not a trusted package file')
        if not f.is_file(): continue
        rel=f.relative_to(root)
        if any(s.startswith('.') for s in rel.parts): continue
        if any(c in str(rel) for c in ('\n','\r','\x00','\\','%')): raise ValueError('ambiguous asset name')
        paths.append(prefix+rel.as_posix())
    if not paths: raise ValueError('empty asset tree')
    # Only the mount's own index; no API/SPA or parent path fallthrough.
    paths.append(prefix)
    return root,paths

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--origin',required=True,help='fixed private Jellyfin http(s)://IPv4:port, no path')
    p.add_argument('--listen',required=True,help='explicit private IPv4:port')
    p.add_argument('--runtime',type=Path,required=True,help='private writable runtime dir')
    p.add_argument('--module',type=Path,required=True)
    p.add_argument('--tls-cert',type=Path)
    p.add_argument('--tls-key',type=Path)
    p.add_argument('--origin-ca',type=Path)
    p.add_argument('--public-host',help='exact external hostname; omit for loopback tests')
    p.add_argument('--trusted-proxy',action='append',default=[],help='fixed cloudflared peer CIDR (repeat). Trust CF-Connecting-IP only from these peers.')
    p.add_argument('--web-root',type=Path)
    p.add_argument('--litefin-root',type=Path)
    p.add_argument('--moonfin-root',type=Path)
    p.add_argument('--no-browser-cookies',action='store_true')
    p.add_argument('--cookie-ttl-seconds',type=int,default=900)
    p.add_argument('--job-ttl-seconds',type=int,default=21600)
    a=p.parse_args()
    host,port=local_address(a.listen)
    listen_is_loopback=ipaddress.ip_address(host).is_loopback
    u=urlsplit(a.origin)
    if u.scheme not in ('http','https') or u.path or u.fragment or u.query or u.username or u.password:
        raise ValueError('origin must be fixed private http(s)://IPv4:port')
    upstream_host,upstream_port=local_address(u.netloc)
    if a.origin!=f'{u.scheme}://{upstream_host}:{upstream_port}': raise ValueError('origin must be canonical')
    if a.origin==f'{u.scheme}://{host}:{port}': raise ValueError('gateway cannot proxy itself')
    tls=bool(a.tls_cert and a.tls_key)
    if bool(a.tls_cert)!=bool(a.tls_key): raise ValueError('both origin listener cert and key are required')
    prod=a.public_host is not None
    if not listen_is_loopback and not prod: raise ValueError('non-loopback requires an explicit public hostname and trusted peer')
    if prod:
        if not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?',a.public_host) or '..' in a.public_host:
            raise ValueError('public hostname must be a canonical lowercase hostname')
        if not tls or not a.trusted_proxy: raise ValueError('public hostname requires TLS and explicit cloudflared peer CIDR(s)')
    if not (1<=a.cookie_ttl_seconds<=3600 and 60<=a.job_ttl_seconds<=86400): raise ValueError('TTL outside bounded profile')
    if u.scheme=='https' and a.origin_ca is None: raise ValueError('explicit trusted Jellyfin origin CA required for https')
    if a.trusted_proxy and not prod: raise ValueError('trusted proxy configured only for explicit public hostname')
    for peer in a.trusted_proxy:
        net=ipaddress.ip_network(peer)
        if net.version!=4 or net.prefixlen!=32: raise ValueError('strict profile requires each cloudflared peer as an exact IPv4 /32')
    peers=a.trusted_proxy or ['127.0.0.1/32']
    # Under a tunnel, NGINX serves origin HTTPS even if its port differs from the public 443.
    public_host=a.public_host or host
    authority=public_host if prod else f'{host}:{port}'
    scheme='https' if tls else 'http'
    base=Path(__file__).resolve().parent
    if a.runtime.is_symlink(): raise ValueError('runtime dir must not be a symlink')
    runtime=a.runtime.resolve()
    if runtime.exists():
        if not runtime.is_dir() or any(runtime.iterdir()):
            raise ValueError('runtime must be a fresh empty private directory; refusing overwrite')
        info=runtime.stat()
        if info.st_uid!=os.geteuid() or info.st_mode&0o077:
            raise ValueError('existing runtime directory must be owned by this user and mode 0700')
    else:
        runtime.mkdir(mode=0o700,parents=True,exist_ok=False)
    for filename in ('gateway.js','request.js','policy.js'):
        # Exclusive destination; never replace existing files or follow output symlinks.
        with (base/filename).open('rb') as src,(runtime/filename).open('xb') as dst:
            shutil.copyfileobj(src,dst)
    module=a.module.resolve(strict=True)
    mounts=[]; assets=[]
    for root,prefix in ((a.web_root,'/web/'),(a.litefin_root,'/litefin/'),(a.moonfin_root,'/Moonfin/Web/')):
        if root:
            absroot,paths=static_files(root,prefix)
            mounts.append((absroot,prefix))
            assets+=paths
    settings={'origin':a.origin,'host':public_host,'authority':authority,'publicOrigin':f'{scheme}://{authority}',
              'externalScheme':scheme,'externalPort':443 if prod else port,'trustedProxy':prod,'metadataCap':524288,'captureWorkCap':2097152,'captureChunkCap':64,'cookies':not a.no_browser_cookies,
              'cookieTTL':a.cookie_ttl_seconds,'jobTTL':a.job_ttl_seconds,'assets':assets}
    with (runtime/'settings.js').open('x') as out:
        out.write('export default '+json.dumps(settings,ensure_ascii=True,separators=(',',':'))+';\n')
    realip=''
    if prod:
        realip='\n'.join(f'    set_real_ip_from {peer};' for peer in peers)+'\n    real_ip_header CF-Connecting-IP;\n    real_ip_recursive off;'
    geo='\n'.join(f'        {peer} 1;' for peer in peers)
    tls_server=''
    if tls:
        tls_server=f'\n        ssl_certificate {q(a.tls_cert.resolve(strict=True))};\n        ssl_certificate_key {q(a.tls_key.resolve(strict=True))};\n        ssl_protocols TLSv1.2 TLSv1.3;'
    upstream_tls=''
    if u.scheme=='https':
        ca=q(a.origin_ca.resolve(strict=True))
        upstream_tls=f'\n    js_fetch_trusted_certificate {ca};\n    js_fetch_verify on;\n    proxy_ssl_verify on;\n    proxy_ssl_trusted_certificate {ca};\n    proxy_ssl_name {upstream_host};\n    proxy_ssl_server_name on;'
    safe_headers='''add_header Cache-Control "private, no-store" always;
            add_header Referrer-Policy "no-referrer" always;
            add_header X-Content-Type-Options nosniff always;'''
    mounts_conf=[]
    for root,prefix in mounts:
        extra=''
        if prefix=='/litefin/':
            extra='\n            add_header Cross-Origin-Opener-Policy same-origin always;\n            add_header Cross-Origin-Embedder-Policy credentialless always;'
        # These redirects are fixed local UI entrypoints; not a proxy public exception.
        mounts_conf.append(f'''        location = {prefix.rstrip('/')} {{ return 308 {prefix}; }}
        location = {prefix} {{ return 302 {prefix}index.html; }}
        location ^~ {prefix} {{
            alias {q(str(root)+'/')};
            index index.html; autoindex off; disable_symlinks on;
            js_access gateway.staticAccess;
            {safe_headers}{extra}
        }}''')
    mounts_text='\n'.join(mounts_conf)
    root_location='location = / { return 302 /web/; }' if a.web_root else 'location = / { return 404; }'
    temp_paths='\n'.join(f'    {name}_temp_path {q(runtime/name)};' for name in ('client_body','proxy','fastcgi','uwsgi','scgi'))
    # No forwarded client headers by default. Metadata headers use same trusted address
    # as ngx.fetch, and direct origin must trust this gateway peer for IP policy.
    proxy=f'''proxy_pass {u.scheme}://jfg_upstream;
            proxy_http_version 1.1;
            proxy_pass_request_headers off;
            proxy_set_header Host {authority};
            proxy_set_header Authorization $jfg_auth;
            proxy_set_header X-Forwarded-For $remote_addr;
            proxy_set_header X-Forwarded-Proto {scheme};
            proxy_set_header X-Forwarded-Host {authority};
            proxy_set_header X-Forwarded-Port {443 if prod else port};
            proxy_set_header User-Agent $http_user_agent;
            proxy_set_header Content-Type $http_content_type;
            proxy_set_header Accept $http_accept;
            proxy_set_header Accept-Language $http_accept_language;
            proxy_set_header Accept-Encoding "";
            proxy_set_header Origin $http_origin;
            proxy_set_header Range $http_range;
            proxy_set_header If-Range $http_if_range;
            proxy_set_header If-None-Match $http_if_none_match;
            proxy_set_header If-Modified-Since $http_if_modified_since;
            proxy_set_header Upgrade $http_upgrade;
            proxy_set_header Connection $jfg_connection_upgrade;
            proxy_set_header Sec-WebSocket-Key $http_sec_websocket_key;
            proxy_set_header Sec-WebSocket-Version $http_sec_websocket_version;
            proxy_set_header Sec-WebSocket-Protocol $http_sec_websocket_protocol;
            proxy_set_header Sec-WebSocket-Extensions $http_sec_websocket_extensions;
            proxy_hide_header Cache-Control;
            proxy_hide_header Expires;
            proxy_hide_header Set-Cookie;
            proxy_hide_header Access-Control-Allow-Origin;
            proxy_hide_header Access-Control-Allow-Credentials;
            proxy_hide_header X-Accel-Redirect;
            proxy_hide_header Refresh;
            proxy_hide_header Location;
            proxy_ignore_headers X-Accel-Redirect X-Accel-Buffering;
            proxy_cache off; proxy_buffering off; proxy_request_buffering on;
            proxy_redirect off; proxy_intercept_errors on;
            error_page 300 301 302 303 305 307 308 = @jfg_redirect_denied;
            {safe_headers}'''
    config=f'''# Generated by render.py; do not expose this listener or bypass Jellyfin directly.
load_module {q(module)};
daemon off;
worker_processes 2;
pid {q(runtime/'nginx.pid')};
# NGINX error formatting can include raw bearer query strings. Do not retain it.
error_log /dev/null emerg;
events {{ worker_connections 512; }}
http {{
    # Safe baseline: no request URI, referrer, headers or query-bearing error output.
    log_format jfg_safe '$status $body_bytes_sent $request_time';
    access_log {q(runtime/'access.log')} jfg_safe;
    error_log /dev/null emerg;
    server_tokens off;
    absolute_redirect off;
    gzip off;
    client_max_body_size 512k;
    client_body_buffer_size 512k;
    client_header_buffer_size 4k;
    large_client_header_buffers 4 16k;
    client_body_timeout 15s;
    client_header_timeout 15s;
    keepalive_timeout 45s;
    proxy_connect_timeout 3s;
    proxy_send_timeout 30s;
    proxy_read_timeout 1h;
    proxy_hide_header X-Powered-By;
    proxy_cache off;
    js_engine qjs;
    js_context_reuse 0;
    js_import gateway from {q(runtime/'gateway.js')};
    js_var $jfg_auth;
    js_var $jfg_cookie_candidate;
    js_var $jfg_cookie_delete;
    js_var $jfg_capture;
    js_var $jfg_capture_bytes;
    js_var $jfg_capture_length;
    js_var $jfg_capture_work;
    js_var $jfg_capture_chunks;
    js_shared_dict_zone zone=browser:4m timeout={a.cookie_ttl_seconds}s evict;
    js_shared_dict_zone zone=jobs:16m timeout={a.job_ttl_seconds}s evict;
    js_fetch_timeout 4s;
    js_fetch_max_response_buffer_size 512k;
    js_fetch_keepalive 16;
    {temp_paths}
    {realip}
    geo $realip_remote_addr $jfg_peer_ok {{
        default 0;
{geo}
    }}
    limit_conn_zone $binary_remote_addr zone=jfg_per_client:1m;
    limit_conn_zone $server_name zone=jfg_total:1m;
    map $http_upgrade $jfg_connection_upgrade {{ default upgrade; '' ''; }}
    types {{
        text/html html htm;
        application/javascript js mjs;
        application/json json map;
        application/wasm wasm;
        text/css css;
        text/plain txt;
        application/xml xml;
        image/png png;
        image/jpeg jpg jpeg;
        image/gif gif;
        image/svg+xml svg;
        image/webp webp;
        image/x-icon ico;
        image/avif avif;
        font/ttf ttf;
        font/otf otf;
        font/woff woff;
        font/woff2 woff2;
        application/manifest+json webmanifest;
        application/octet-stream bin dat;
    }}
    default_type application/octet-stream;
    upstream jfg_upstream {{
        server {u.netloc};
        keepalive 16;
    }}{upstream_tls}
    server {{
        listen {a.listen}{' ssl' if tls else ''} default_server;
        server_name _;{tls_server}
        return 444;
    }}
    server {{
        listen {a.listen}{' ssl' if tls else ''};
        server_name {public_host};{tls_server}
        limit_conn jfg_total 128;
        limit_conn jfg_per_client 32;
        {root_location}
{mounts_text}
        location @jfg_redirect_denied {{ return 502; }}
        # Body capture is strictly limited to bounded JSON PlaybackInfo metadata.
        location ~* "^/Items/(?:[0-9a-f]{{32}}|[0-9a-f]{{8}}(?:-[0-9a-f]{{4}}){{3}}-[0-9a-f]{{12}})/PlaybackInfo$" {{
            js_access gateway.access;
            js_header_filter gateway.playbackHeaders;
            js_body_filter gateway.playbackBody buffer_type=buffer;
            {proxy}
        }}
        location / {{
            js_access gateway.access;
            js_header_filter gateway.headers;
            {proxy}
        }}
    }}
}}
'''
    with (runtime/'nginx.conf').open('x') as out:
        out.write(config)
    print(runtime/'nginx.conf')

if __name__=='__main__':
    main()
