#!/usr/bin/env python3
"""Positive real stock Web smoke test. Run only inside tests/fixture/with-server.sh.
Set JF_BROWSER_ORIGIN to a loopback test gateway to test the gateway rather than fixture origin.
Set JF_CHROMIUM for a preinstalled Chromium executable. Never export traces or console logs.
"""
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl
from playwright.sync_api import sync_playwright

def classify(url):
    p = urlsplit(url).path.lower()
    if "/users/authenticatebyname" in p: return 'sign_in'
    if "/images/" in p and "/items/" in p: return 'art'
    if "playbackinfo" in p: return 'playback_info'
    if ".m3u8" in p: return 'hls_playlist'
    if p.endswith((".ts",".mp4",".m4s")) and ("hls" in p or "segment" in p): return 'hls_part'
    if "/stream" in p and ("/videos/" in p or "/audio/" in p): return 'stream'
    if "/sessions/playing" in p: return 'playing_report'
    return 'other'

def main():
    root = Path(os.environ["JF_TEST_ROOT"]).resolve()
    fixture_file = Path(os.environ["JF_FIXTURE"]).resolve()
    assert root.name.startswith("jfg-instance.") and fixture_file == root / "accounts.json"
    fx = json.loads(fixture_file.read_text())
    origin = os.environ.get("JF_BROWSER_ORIGIN", fx['origin']).rstrip("/")
    target = urlsplit(origin)
    assert target.hostname in {"127.0.0.1","localhost","::1"} and not target.username and not target.password and not target.query and not target.fragment
    account = fx['accounts']['viewer']; movie = fx["items"]["public"]
    classes = Counter(); auth_shapes=Counter(); blocked=Counter(); stage = 'starting Chromium'
    def safe_shape(addr):
        path=re.sub(r'(?i)\b(?:[a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})\b','{id}',addr.path)
        # Exclude all file assets / redirect locations; capture only loopback API route grammar.
        if path.lower().startswith('/web/'): return '/web/{asset}'
        return path
    result = {'client':'stock Jellyfin Web','chromium':None,'login':False,'restored_session':False,'moving_video':False,'seek':False,'art_http_ok':False}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("JF_CHROMIUM"),args=["--autoplay-policy=no-user-gesture-required","--disable-dev-shm-usage"])
        result['chromium'] = browser.version
        context = browser.new_context(viewport={"width":1280,"height":800},locale="en-US",service_workers="block")
        # No screenshots/HAR/console/Playwright traces (all may contain test tokens). Explicitly prohibit HTTP(S) off-origin and WS off-origin.
        def allow(route):
            dst = urlsplit(route.request.url)
            if (dst.scheme, dst.netloc) == (target.scheme,target.netloc): route.continue_()
            else: route.abort()
        context.route("**/*",allow)
        if hasattr(context, "route_web_socket"):
            def allow_ws(ws):
                dst=urlsplit(ws.url)
                if dst.scheme == ("wss" if target.scheme=="https" else "ws") and dst.netloc==target.netloc: ws.connect_to_server()
                else: ws.close()
            context.route_web_socket("**/*",allow_ws)
        pg = context.new_page(); pg.set_default_timeout(22000)
        closing=False; observation_errors=[]
        def record_observation(res):
            if urlsplit(res.url).netloc!=target.netloc: return
            group = classify(res.url)
            addr=urlsplit(res.url)
            if 400 <= res.status < 600:
                names=','.join(sorted({k.lower() for k,v in parse_qsl(addr.query)}))
                shape=(res.status, res.request.method, safe_shape(addr), names)
                blocked[shape] += 1
                if blocked[shape] == 1:
                    carrier=res.request.header_value('authorization') or ''
                    matched=re.search(r'(?i)\btoken="([^"]*)"',carrier)
                    if matched:
                        opaque=matched.group(1)
                        if not opaque: signal="empty_token"
                        elif opaque.lower() in ("null","undefined"): signal="nullish_placeholder"
                        elif re.fullmatch(r"[a-fA-F0-9]{32}",opaque): signal="valid_format_token"
                        else: signal="other_nonempty_token"
                    else: signal="metadata" if carrier else "none"
                    print("fixture blocked:",json.dumps({"status":res.status,"method":res.request.method,"route":safe_shape(addr),"query_keys":names,"auth_header":signal,"cookie_present":bool(res.request.header_value('cookie'))}),flush=True)
            if group=='art' and movie['id'].replace('-','').lower() in addr.path.replace('-','').lower():
                group='movie_art'
            if group!='other':
                classes[(group,res.status)] +=1
                keys={k.lower() for k,v in parse_qsl(addr.query) if v}
                header=res.request.header_value('authorization') or ''
                signals=[]
                if keys.intersection({'apikey','api_key'}): signals.append('query')
                if re.search(r'(?i)\btoken="[^"]+"',header): signals.append('header')
                if res.request.header_value('cookie'): signals.append('cookie_present')
                auth_shapes[(group,'+'.join(signals) if signals else 'none_visible')] += 1
                if group == 'hls_playlist':
                    values = dict(parse_qsl(addr.query))
                    # Only allow protocol enum/boolean/number values in fixture diagnostics. Never output auth/session/device data.
                    safe_values = {k.lower():v for k,v in values.items() if k.lower() in {'starttimeticks','actualsegmentlengthticks','segmentcontainer','container','audiocodec','videocodec','subtitlecodec','transcodereasons','segmentlength','minsegments','enableautostreamcopy','allowaudiostreamcopy','allowvideostreamcopy','enableadaptivebitratestreaming','breakonnonkeyframes','subtitlemethod','requireavc','audiosamplerate','audiobitrate','videobitrate','maxframerate','framerate','profile','level','audiostreamindex','videostreamindex','subtitlestreamindex','h264-profile','h264-level','h264-rangetype','h264-videobitdepth','context'} and re.fullmatch(r'[A-Za-z0-9_,.-]{1,48}',v)}
                    print('fixture playlist:',json.dumps({"status":res.status,"route":safe_shape(addr),"query_keys":sorted(keys),"noncredential_options":safe_values}),flush=True)
        def record(res):
            if closing:return
            try:record_observation(res)
            except Exception as exc:
                # A pending response-header query can finish after page teardown.
                # Never print a raw browser traceback (URLs can carry fixture tokens).
                if not closing:observation_errors.append(type(exc).__name__)
        pg.on("response",record)
        try:
            stage='open login'; pg.goto(origin+'/web/index.html',wait_until="domcontentloaded")
            # Server-bundled Web typically auto-detects the server. If prompted, use only the fixture.
            pg.wait_for_selector('#txtServerHost:visible,#txtManualName:visible,.btnManual:visible',timeout=45000)
            if pg.locator('#txtServerHost:visible').count():
                pg.locator('#txtServerHost:visible').fill(origin); pg.locator('.addServerForm button[type=submit]').click()
            pg.wait_for_selector('#txtManualName:visible,.btnManual:visible')
            if not pg.locator('#txtManualName:visible').count(): pg.locator('.btnManual:visible').click()
            stage='ordinary password login'
            pg.locator('#txtManualName:visible').fill(account['username']); pg.locator('#txtManualPassword:visible').fill(account['password'])
            with pg.expect_response(lambda r: classify(r.url)=='sign_in') as login:
                pg.locator('.manualLoginForm button[type=submit]:visible').click()
            assert login.value.status==200
            pg.wait_for_function("() => !document.querySelector('#txtManualName')?.offsetWidth")
            result['login']=True
            stage='restore ordinary saved Web session after reload'; pg.reload(wait_until='domcontentloaded')
            if not re.fullmatch(r'[A-Fa-f0-9-]+',movie['id']): raise ValueError("invalid synthetic movie ID")
            # Detail route bookmarked from a signed-in session; no server token or session injected.
            # Stable Web routes use hash history. Use item UUID from isolated seed, just as a bookmark.
            pg.goto(origin+'/web/index.html#/details?id='+movie['id'],wait_until='domcontentloaded')
            pg.locator('.btnPlay:visible').first.wait_for(timeout=40000); result['restored_session']=True
            stage='web playback'; pg.locator('.btnPlay:visible').first.click()
            pg.wait_for_function("() => Array.from(document.querySelectorAll('video')).some(v=>v.readyState>=2 && v.currentTime>0.15 && v.videoWidth>0)",timeout=45000)
            result['moving_video']=True
            stage='seek'; seek_to=pg.evaluate("() => {let v=[...document.querySelectorAll('video')].find(v=>v.videoWidth); let target=Math.min(8,v.duration-2);if(!(target>1)) return null;v.currentTime=target; return target;}")
            assert seek_to is not None
            pg.wait_for_function("t=>[...document.querySelectorAll('video')].some(v=>!v.seeking && !v.paused && v.currentTime>t+.1)",arg=seek_to,timeout=14000)
            result['seek']=True
            if observation_errors:raise RuntimeError('response observation failed')
            result['art_http_ok']=any(k=='movie_art' and 200<=s<300 and n>0 for (k,s),n in classes.items())
            result['blocked']=[{"status":status,"method":method,"path":path,"query_keys":keys,"n":n}
                               for (status,method,path,keys),n in sorted(blocked.items())]
            result['signals']={f'{k}.{s}':n for (k,s),n in sorted(auth_shapes.items())}
            result['response_counts']={f'{k}.{s}':n for (k,s),n in sorted(classes.items())}
            print(json.dumps(result,sort_keys=True))
            if os.environ.get('JF_REQUIRE_ART')=='1' and not result['art_http_ok']: return 1
            if os.environ.get('JF_FIXTURE_FORCE_TRANSCODE')=='1':
                for kind in ('hls_playlist','hls_part'):
                    if not any(k==kind and 200<=s<300 and n>0 for (k,s),n in classes.items()): return 1
            return 0
        except Exception as exc:
            # Playwright exceptions often contain full token-bearing URLs and form data. Emit bounded evidence only.
            result.update(stage=stage,error_type=type(exc).__name__)
            result['blocked']=[{"status":status,"method":method,"path":path,"query_keys":keys,"n":n}
                               for (status,method,path,keys),n in sorted(blocked.items())]
            result['signals']={f'{k}.{s}':n for (k,s),n in sorted(auth_shapes.items())}
            result['response_counts']={f'{k}.{s}':n for (k,s),n in sorted(classes.items())}
            print(json.dumps(result,sort_keys=True),flush=True)
            return 1
        finally:
            closing=True
            pg.remove_listener("response",record)
            context.close(); browser.close()

if __name__=="__main__": sys.exit(main())
