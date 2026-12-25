#!/usr/bin/env python3
"""Positive, real Litefin browser smoke test on a new local fixture only.

Run via tests/fixture/with-server.sh with JF_LITEFIN_PLUGIN_ZIP set. JF_GATEWAY
can supply a loopback gateway for the exact same test. Never save a HAR, traces,
screenshots, page HTML, full URLs, headers, credentials, or request bodies.
"""
import json, os, re, sys, time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

origin = os.environ.get("JF_GATEWAY") or os.environ["JF_ORIGIN"]
u = urlsplit(origin)
if u.hostname != "127.0.0.1" or u.scheme not in ("http","https") or u.username or u.password or u.query or u.fragment:
    raise SystemExit("Local fixture origin required")
origin = origin.rstrip("/")
fixture = json.loads(Path(os.environ["JF_FIXTURE"]).read_text())
viewer = fixture["accounts"]["viewer"]
movie = fixture["items"]["public"]
stage = "launch"; result = {"observed":{}, "tests":{}}
counts=Counter()

def summary(r):
    path = urlsplit(r.url).path.lower()
    if "authenticatebyname" in path: return "sign-in"
    if "playbackinfo" in path: return "playback-info"
    if path.endswith(".m3u8"): return "hls-playlist"
    if path.endswith((".ts",".m4s",".mp4")) and "/videos/" in path:
        return "hls-part" if "/hls" in path else "video"
    if "/videos/" in path and "stream" in path: return "video"
    if path.endswith("/system/info/public"): return "server-info"
    return None

def component_state(page):
    return page.evaluate("""() => [...document.querySelectorAll('movi-player,video')].map(e=>({tag:e.tagName.toLowerCase(), t:Number(e.currentTime)||0, dur:Number.isFinite(e.duration) ? e.duration : null, ready:e.readyState, paused:!!e.paused})).filter(e=>e.t>0||e.dur>0)""")

def run():
    global stage
    with sync_playwright() as pw:
        opts=dict(args=["--disable-dev-shm-usage","--autoplay-policy=no-user-gesture-required"])
        if os.getenv("JF_CHROMIUM"): opts["executable_path"]=os.environ["JF_CHROMIUM"]
        b=pw.chromium.launch(**opts)
        result["browser"]=b.version
        context=b.new_context(viewport={"width":1280,"height":850},service_workers="block")
        page=context.new_page()
        def intercept(route):
            s=urlsplit(route.request.url)
            if s.scheme in ("data","blob") or (s.scheme,s.hostname,s.port)==(u.scheme,u.hostname,u.port): route.continue_()
            else: route.abort()
        context.route("**/*",intercept)
        def response(r):
            k=summary(r)
            if k:
                counts[(k,r.status)] += 1
                if k=="video" and r.status==206: result["tests"]["byte-range-206"]=True
        page.on("response",response)
        page.set_default_timeout(12000)
        stage="load app"; entry=page.goto(origin+"/litefin/",wait_until="domcontentloaded")
        if entry.status != 200: raise RuntimeError(f"plugin HTTP {entry.status}")
        page.wait_for_function("document.title.toLowerCase().includes('litefin')")
        result["tests"]["web-entry"]=True
        result["platform"]=page.evaluate("({crossOriginIsolated, webCodecs:typeof VideoDecoder==='function', wasm:typeof WebAssembly==='object'})")
        stage="server discovery"
        page.locator(".manual-login-btn:visible,#manual-username:visible").first.wait_for()
        if page.locator(".manual-login-btn:visible").count(): page.locator(".manual-login-btn:visible").first.click()
        stage="login"
        for selector,name in (("#manual-username","username"),("#manual-password","password")):
            field=page.locator(selector+":visible");field.click();field.fill(viewer[name])
        with page.expect_response(lambda r: summary(r)=="sign-in") as rx: page.locator(".manual-signin-btn:visible").click()
        if rx.value.status!=200: raise RuntimeError("Login rejected")
        page.wait_for_timeout(1200)
        result["tests"]["ordinary-ui-login"]=True
        stage="open fixture detail"
        # Standard client hash-router deep link; item ID belongs to this fixture.
        page.goto(origin+"/litefin/#/details/"+movie["id"],wait_until="domcontentloaded")
        play=page.locator(".play-btn:visible,.resume-btn:visible").first
        play.wait_for(timeout=20000)
        page.wait_for_function("(name)=>document.body.innerText.toLowerCase().includes(name.toLowerCase())",arg=movie["name"],timeout=12000)
        stage="start playback"
        play.click()
        deadline=time.monotonic()+35; state=[]
        while time.monotonic()<deadline:
            page.wait_for_timeout(350);state=component_state(page)
            if any(e["t"]>1 and not e["paused"] for e in state): break
        else: raise RuntimeError("No advancing playhead")
        result["tests"]["playback-advanced"]=True
        result["observed"]["element"]=max(state,key=lambda s:s["t"])["tag"]
        result["observed"]["playhead_seconds"]=max(round(s["t"],2) for s in state)
        # Exercise the user-facing seek control; report as verified only on observed jump.
        stage="seek"; before=max(e["t"] for e in state);page.keyboard.press("ArrowRight");page.wait_for_timeout(1600)
        after=max([e["t"] for e in component_state(page)]+[0])
        result["tests"]["keyboard-seek-observed"]=after>before+3
        if not result["tests"]["keyboard-seek-observed"]: raise RuntimeError("Seek did not jump")
        if os.getenv("JF_FIXTURE_FORCE_TRANSCODE")=="1":
            stage="verify actual HLS transport"
            result["tests"]["forced-hls-observed"]=all(
                any(k==kind and 200<=code<300 and n>0 for (k,code),n in counts.items())
                for kind in ("hls-playlist","hls-part"))
            if not result["tests"]["forced-hls-observed"]:raise RuntimeError("No actual HLS request")
        b.close()

try:
    run()
except Exception as exc:
    result["failure"]={"stage":stage,"type":type(exc).__name__}
    if isinstance(exc,RuntimeError) and str(exc) in ("No advancing playhead","Login rejected","Fixture detail not shown"):result["failure"]["reason"]=str(exc)
finally:
    result["http"]={f"{k} {s}":n for (k,s),n in sorted(counts.items())}
    print(json.dumps(result,sort_keys=True))
sys.exit(1 if "failure" in result else 0)
