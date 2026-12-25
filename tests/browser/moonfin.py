#!/usr/bin/env python3
"""Actual unmodified Moonfin browser journey in the isolated Jellyfin fixture.

Required JF_MOONFIN_BUNDLE = official moonfin-web-v3.2.0.tar.gz,
JF_NGINX = NGINX executable; optional JF_CHROMIUM = Chromium executable.
JF_BROWSER_ORIGIN overrides the fixture's HTTP origin for gateway tests.
A private, temporary front mount serves only the immutable app release and
delegates all API/media requests to the specified target. It is not the gateway.
"""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'integration'))
from support import load, loopback, require

DIGEST = 'f652b9040986968b5180289c60165c26fe5e4fb8883ce228e428236046b65261'
REV = 'd0eb05edd1cef0602fbb4483dc924f878547f00c'


@contextlib.contextmanager
def mount(fixture_root, target):
    upstream = loopback(target)
    bundle = Path(os.environ['JF_MOONFIN_BUNDLE']).resolve(strict=True)
    with bundle.open('rb') as f:
        require(hashlib.file_digest(f, 'sha256').hexdigest() == DIGEST,
                'unexpected Moonfin release digest')
    with tempfile.TemporaryDirectory(dir=fixture_root) as tmp:
        tmp = Path(tmp)
        web = tmp / 'html/Moonfin/Web'
        web.mkdir(parents=True)
        with tarfile.open(bundle) as tar:
            for member in tar:
                require((member.isfile() or member.isdir()) and
                        (web / member.name).resolve().is_relative_to(web), 'unsafe release member')
            tar.extractall(web, filter='data')
        manifest = json.loads((web / 'build-manifest.json').read_text())
        require(manifest['commit'] == REV and manifest['version'] == '3.2.0',
                'unexpected release build manifest')
        # Supported runtime config, not modified binary/client source. No network discovery in the lab.
        config = json.loads((web / 'config.json').read_text())
        config['enableWebRtcScan'] = False
        (web / 'config.json').write_text(json.dumps(config))
        (tmp / 'logs').mkdir()
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            port = s.getsockname()[1]
        tls = ''
        if upstream.scheme == 'https':
            ca = Path(os.environ['JF_GATEWAY_CA']).resolve(strict=True)
            shutil.copyfile(ca, tmp / 'fixture-ca.pem')
            # Test certificate must include 127.0.0.1; never disable verification.
            tls = 'proxy_ssl_verify on; proxy_ssl_server_name on; proxy_ssl_name 127.0.0.1; proxy_ssl_trusted_certificate fixture-ca.pem;'
        conf = '''
worker_processes 1; daemon off; master_process off; pid nginx.pid; error_log stderr crit;
events { worker_connections 128; }
http { access_log off; client_body_temp_path body; proxy_temp_path proxy;
fastcgi_temp_path fastcgi; uwsgi_temp_path uwsgi; scgi_temp_path scgi;
map $http_upgrade $con {default upgrade; '' close;}
types {text/html html; application/javascript js mjs; application/wasm wasm;
application/json json; text/css css; image/svg+xml svg; image/png png; font/woff2 woff2;}
server {listen 127.0.0.1:PORT; server_name localhost;
location ^~ /Moonfin/Web/ {root html; index index.html;
add_header Cross-Origin-Opener-Policy same-origin always;
add_header Cross-Origin-Embedder-Policy require-corp always;
add_header Cross-Origin-Resource-Policy same-origin always;}
location / {proxy_pass ORIGIN; TLS
proxy_set_header Host $http_host; proxy_http_version 1.1; proxy_set_header Upgrade $http_upgrade;
proxy_set_header Connection $con; proxy_buffering off;}
} }'''.replace('PORT', str(port)).replace('ORIGIN', f'{upstream.scheme}://127.0.0.1:{upstream.port}').replace('TLS', tls)
        (tmp / 'nginx.conf').write_text(conf)
        nginx = os.environ.get('JF_NGINX') or shutil.which('nginx')
        require(bool(nginx), 'missing NGINX executable')
        proc = subprocess.Popen([nginx, '-p', str(tmp), '-c', str(tmp / 'nginx.conf')],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(60):
                if proc.poll() is not None:
                    raise RuntimeError('static mount did not start')
                try:
                    with socket.create_connection(('127.0.0.1', port), timeout=.1):
                        break
                except OSError:
                    time.sleep(.1)
            else:
                raise RuntimeError('static mount not reachable')
            yield f'http://127.0.0.1:{port}'
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


phase='fixture'
response_codes={}

def run():
    global phase
    fixture_root, fx = load()
    target = os.environ.get('JF_BROWSER_ORIGIN') or fx['origin']
    loopback(target)
    # The gateway itself mounts the audited release tree. Preserve real TLS/Host, not a second listener.
    direct_gateway=bool(os.environ.get("JF_GATEWAY") and target==os.environ.get("JF_GATEWAY") and os.environ.get("JF_MOONFIN_ROOT"))
    target_mount=contextlib.nullcontext(target) if direct_gateway else mount(fixture_root, target)
    with target_mount as base, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('JF_CHROMIUM') or None,
            args=['--disable-dev-shm-usage', '--autoplay-policy=no-user-gesture-required',
                  '--enable-unsafe-swiftshader', '--force-renderer-accessibility'])
        ctx = browser.new_context(service_workers='block', viewport={'width': 1280, 'height': 800})
        ctx.route('**/*', lambda r: r.continue_() if
                  urlsplit(r.request.url).netloc == urlsplit(base).netloc else r.abort())
        pg = ctx.new_page()
        forced=os.environ.get('JF_FIXTURE_FORCE_TRANSCODE')=='1'
        stages = {'login': False, 'playbackInfo': False}
        if forced:stages.update(hlsPlaylist=False,hlsPart=False)
        else:stages['stream206']=False
        def mark(res):
            uri = urlsplit(res.url)
            if uri.netloc != urlsplit(base).netloc:
                return
            p = uri.path.lower()
            if p.startswith('/moonfin/web/'):
                suffix=Path(p).suffix.lower()
                label='static-'+(suffix if suffix in ('.html','.js','.mjs','.json','.wasm','.woff2') else 'other')
            elif p.endswith('/system/info/public'):label='public-info'
            elif p.endswith('/users/public'):label='public-users'
            elif p.endswith('/authenticatebyname'):label='login'
            elif p.endswith('/playbackinfo'):label='playback'
            elif p.endswith('.m3u8'):label='hls-playlist'
            elif p.startswith('/videos/') and '/hls' in p and p.endswith(('.m4s','.ts','.mp4')):label='hls-part'
            else:label='api-other'
            key=label+' '+str(res.status)
            response_codes[key]=response_codes.get(key,0)+1
            if p.endswith('/users/authenticatebyname') and res.status == 200:
                stages['login'] = True
            if p.endswith('/playbackinfo') and res.status == 200:
                stages['playbackInfo'] = True
            if not forced and p.startswith('/videos/') and '/stream' in p and res.status == 206:
                stages['stream206'] = True
            if forced and res.status in (200,206):
                if label=='hls-playlist':stages['hlsPlaylist']=True
                if label=='hls-part':stages['hlsPart']=True
        pg.on('response', mark)
        pg.goto(base + '/Moonfin/Web/', wait_until='domcontentloaded')
        # Flutter intentionally defaults to canvas. Enable its real accessibility tree.
        locate = pg.locator('flt-semantics-placeholder')
        saved = pg.get_by_role('button', name=re.compile(r'127\.0\.0\.1|12\.4\.0'))
        for _ in range(100):
            if locate.count():
                locate.first.evaluate('e=>e.click()')
            if saved.count():
                break
            pg.wait_for_timeout(300)
        phase='select-server'
        saved.first.click(timeout=12000)
        phase='password-login'
        pg.get_by_role('button', name='Password', exact=True).click(timeout=15000)
        a = fx['accounts']['viewer']
        for field in ('username', 'password'):
            box = pg.get_by_role('textbox', name=field, exact=False)
            box.click()
            pg.wait_for_timeout(350)  # Flutter switches from semantics to text editing.
            pg.keyboard.press('Control+a')
            pg.keyboard.insert_text(a[field])
            pg.wait_for_timeout(250)
            require(box.input_value() == a[field], 'input not ready')
        pg.get_by_role('button', name=re.compile(r'^Sign In$', re.I)).click()
        phase='skip-onboarding'
        pg.get_by_role('button', name='Skip setup').click(timeout=35000)
        pg.wait_for_timeout(1500)
        # Ordinary client detail route and real Play control; never synthesize the media URL.
        phase='fixture-detail'
        pg.evaluate('(p)=>{window.location.hash=p}', '/item/' + fx['items']['public']['id'])
        play = pg.get_by_role('button', name='Play', exact=True)
        play.wait_for(state='visible', timeout=20000)
        play.evaluate('e=>e.click()')  # Accessibility activation avoids overlapping Flutter semantics containers.
        phase='decode'
        video = pg.locator('video').first
        video.wait_for(state='attached', timeout=20000)
        for _ in range(90):
            if video.evaluate('v=>v.readyState>=3 && v.videoWidth>0 && v.currentTime>0.2'):
                break
            pg.wait_for_timeout(150)
        else:
            raise AssertionError('no decoded playing frames')
        phase='seek'
        video.evaluate('v=>{v.currentTime=9}')
        for _ in range(80):
            seek = video.evaluate('v=>({time:v.currentTime,ready:v.readyState,width:v.videoWidth})')
            if seek['time'] >= 9.25 and seek['ready'] >= 3 and seek['width'] > 0:
                break
            pg.wait_for_timeout(150)
        else:
            raise AssertionError('seek did not resume')
        require(all(stages.values()), 'ordinary login, playback info or range response missing')
        print(json.dumps({'client': 'Moonfin 3.2.0', 'browser': browser.version,
              'target': 'origin' if target == fx['origin'] else 'gateway', 'stages': stages,
              'decodedWidth': seek['width'], 'postSeekSeconds': round(seek['time'], 2),'forcedHLS':forced}))
        ctx.close()
        browser.close()


if __name__ == '__main__':
    try:
        run()
    except Exception as exc:
        # Playwright exceptions can include credential-bearing URLs. No raw text, DOM or traces.
        print(json.dumps({'client':'Moonfin', 'failure':type(exc).__name__,'stage':phase,'http_classes':response_codes}), file=sys.stderr)
        raise SystemExit(1) from None
