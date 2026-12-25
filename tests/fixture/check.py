"""Defensive checks against an isolated, generated local Jellyfin instance only."""
from pathlib import Path
import json, os, secrets, subprocess, sys
from support import load, request, auth, stream, run_safely
from urllib.parse import quote

def main():
    root, f = load()
    base = f["origin"]
    viewer = f["accounts"]["viewer"]
    admin = f["accounts"]["admin"]
    restricted = f["accounts"]["restricted"]
    item = f["items"]["public"]["id"]
    patched = bool(os.environ.get("JF_MEDIA_PLUGIN_ZIP"))
    count = 0
    def ck(condition, label):
        nonlocal count
        if not condition: raise AssertionError(label)
        print("PASS "+label, flush=True)
        count+=1
    def get(path, account=None, method="GET", body=None, headers=None):
        h = auth(account) if account else {}
        if body is not None: h["Content-Type"]="application/json"
        h.update(headers or {})
        return request(base, path, h, method, json.dumps(body).encode() if body is not None else None)
    if patched:
        ck("Media Authorization bound 11 actions and 16 method-route selectors" in (root/"server.log").read_text(),
           "MVC convention matched 11 pinned actions and 16 selectors")
    ck(get("/System/Info/Public")[0]==200,"public discovery unchanged")
    ck(get("/web/index.html")[0]==200,"native public static web unchanged")
    ck(get("/Items/"+item+"/Images/Primary")[0]==200,"public artwork unchanged")
    path=stream(f["items"]["public"])
    rng={"Range":"bytes=0-127"}
    status, _, data, *_=get(path,viewer,headers=rng)
    source=next((root/"public").glob("*.mp4")).read_bytes()
    ck(status==206 and data==source[:128],"valid user header direct media byte range")
    ck(get(path+"&ApiKey="+quote(viewer["token"]),headers=rng)[0]==206,"valid user query direct media")
    ck(get(path,viewer,method="HEAD")[0]==200,"authenticated HEAD direct media")
    status, _, data, *_=get(path,headers=rng)
    ck((status in (401,403) and len(data)<128) if patched else (status==206 and data==source[:128]),"anonymous direct media "+("denied" if patched else "baseline reproduced on generated fixture"))
    canary = Path(__file__).resolve().parents[2] / "tools/verify-ingress.py"
    canary_cmd = [sys.executable,str(canary),"--url",base,"--item",item,"--allow-http-loopback"]
    canary_env = {**os.environ,"JF_CANARY_TOKEN":viewer["token"]}
    if not patched:
        ck(subprocess.run(canary_cmd,env=canary_env).returncode != 0,
            "operator ingress canary detects the absent plugin")
        print("BASELINE "+str(count)+" local checks",flush=True);return
    ck(get(path,{"token":secrets.token_hex(16)},headers=rng)[0] in (401,403),"invalid token denied")
    ck(get(path,method="HEAD")[0] in (401,403),"anonymous direct media HEAD denied")
    # These are guarded action-family existence checks, not discovery or reading of real media.
    dummy="00000000000000000000000000000001"
    denied=[
        ("/Videos/"+item+"/stream?Static=true","video stream without extension"),
        ("/Audio/"+dummy+"/stream","audio stream"),
        ("/Audio/"+dummy+"/stream.mp3","audio stream by container"),
        ("/Audio/"+dummy+"/hls/fixture/stream.mp3","legacy audio HLS segment"),
        ("/Audio/"+dummy+"/hls/fixture/stream.aac","legacy alternate audio HLS segment"),
        ("/Videos/"+item+"/hls/fixture/fixture.ts","legacy video HLS segment"),
        ("/Videos/"+item+"/"+item+"/Subtitles/0/Stream.srt","subtitle stream"),
        ("/Videos/"+item+"/"+item+"/Subtitles/0/0/Stream.srt","subtitle stream with timestamp"),
        ("/Videos/"+item+"/"+item+"/Attachments/0","video attachment"),
        ("/LiveTv/LiveStreamFiles/fixture/stream.ts","live stream file (unsupported in VOD profile)"),
        ("/LiveTv/LiveRecordings/fixture/stream","live recording file (unsupported in VOD profile)"),
    ]
    for p,label in denied: ck(get(p)[0] in (401,403),"anonymous "+label+" denied")
    for p,label in denied[:3]:
        ck(get(p,method="HEAD")[0] in (401,403),"anonymous "+label+" HEAD denied")
    # Real external subtitle on locally generated fixture. Query media info only as viewer.
    st,_,raw,*_=get("/Items/"+item+"/PlaybackInfo",viewer)
    ck(st==200,"ordinary authenticated PlaybackInfo unchanged")
    media=json.loads(raw)["MediaSources"][0]
    subtitle=next(x for x in media["MediaStreams"] if x.get("Type")=="Subtitle")
    subtitle_path="/Videos/"+item+"/"+media["Id"]+"/Subtitles/"+str(subtitle["Index"])+"/Stream.srt"
    st,_,raw,*_=get(subtitle_path,viewer)
    ck(st==200 and b"Synthetic cue one" in raw,"authenticated generated subtitle retrieval")
    ck(get("/Items/"+item+"/Download",viewer)[0]==200,"already protected original download unchanged")
    ck(get("/Items/"+item+"/Download")[0] in (401,403),"already protected download still denies anonymous")
    ck(get("/Auth/Keys?App=NativeProof",admin,"POST")[0]==204,"generated disposable server API key")
    st,_,raw,*_=get("/Auth/Keys",admin)
    key=next(x["AccessToken"] for x in json.loads(raw)["Items"] if x.get("AppName")=="NativeProof")
    ck(get("/System/Info",{"token":key})[0]==200,"server API key still accepted by existing protected control route")
    ck(get(path,{"token":key},headers=rng)[0] in (401,403),"user-only added media policy rejects valid non-user API key")
    ck(get(path+"&ApiKey="+quote(key),headers=rng)[0] in (401,403),"user-only added media policy rejects API key query")
    subprocess.run([sys.executable,str(Path(__file__).with_name("probe-vod-hls.py"))],check=True)
    ck(True,"native TS and fMP4 HLS positive; existing authorization still works")
    st,_,raw,*_=get("/Users/AuthenticateByName",method="POST",
        body={"Username":viewer["username"],"Pw":viewer["password"]},
        headers={"Authorization":'MediaBrowser Client="ProofFixture", Device="Ephemeral", DeviceId="proof-revoke", Version="1"'})
    ck(st==200,"ordinary anonymous password sign-in unchanged")
    fresh={"token":json.loads(raw)["AccessToken"]}
    ck(get(path,fresh,headers=rng)[0]==206,"new session media works")
    ck(get("/Sessions/Logout",fresh,method="POST")[0]==204,"fixture session revoked")
    ck(get(path,fresh,headers=rng)[0] in (401,403),"revoked user no longer admitted")
    st,_,raw,*_=get("/Users/"+restricted["id"],admin)
    policy=json.loads(raw)["Policy"];policy["IsDisabled"]=True
    ck(get("/Users/"+restricted["id"]+"/Policy",admin,"POST",policy)[0]==204,"fixture account disabled")
    ck(get(path,restricted,headers=rng)[0] in (401,403),"disabled user denied")
    ck(get(path,viewer,headers=rng)[0]==206,"unrelated valid user still admitted")
    subprocess.run(canary_cmd,env=canary_env,check=True)
    ck(True,"operator ingress canary positive/negative check")
    print("PLUGIN "+str(count)+" local checks",flush=True)
run_safely(main)
