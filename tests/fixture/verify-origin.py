"""Contract checks of supported authenticated APIs in an isolated synthetic instance."""
import json, os, urllib.request, urllib.error, urllib.parse
from pathlib import Path
f=json.loads(Path(os.environ["JF_FIXTURE"]).read_text())
origin=os.environ["JF_ORIGIN"]
assert origin.startswith("http://127.0.0.1:") and origin==f["origin"]
o=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def request(path,key="viewer",method="GET",body=None):
    token=f["accounts"][key]["token"]
    req=urllib.request.Request(origin+path,method=method,headers={"Authorization":f'MediaBrowser Token="{token}"',"Content-Type":"application/json"},data=json.dumps(body).encode() if body is not None else None)
    try:
        with o.open(req,timeout=10) as r:
            raw=r.read()
            return r.status,json.loads(raw) if raw else None
    except urllib.error.HTTPError as e: return e.code,None
def ok(c,msg):
    if not c: raise AssertionError(msg)
    print("PASS "+msg)
for key in ["viewer","restricted"]:
    status,me=request("/Users/Me",key)
    ok(status==200 and me["Id"]==f["accounts"][key]["id"] and not me["Policy"]["IsDisabled"],key+" has own enabled user identity")
    for lib, item in f["items"].items():
        allowed=(key=="viewer" or lib=="public")
        status,data=request("/Items/"+item["id"],key)
        ok(status==(200 if allowed else 404),key+" / "+lib+" item visibility")
        if allowed:
            ok(data["Id"]==item["id"] and data["PlayAccess"]=="Full" and data["CanDownload"]==(key=="viewer"),key+" / "+lib+" item policy")
            ok("Primary" in data["ImageTags"],key+" / "+lib+" imports synthetic poster")
        status,pi=request("/Items/"+item["id"]+"/PlaybackInfo",key)
        ok(status==(200 if allowed else 404),key+" / "+lib+" scoped playback-information decision")
        if allowed: ok(not pi.get("ErrorCode") and any(x["Id"]==item["id"] for x in pi["MediaSources"]),key+" / "+lib+" own source in allowed list")
status, _=request("/Sessions/Logout","viewer","POST")
ok(status==204,"viewer logout")
status,_=request("/Users/Me","viewer")
ok(status in (401,403),"logged-out viewer no longer validates")
