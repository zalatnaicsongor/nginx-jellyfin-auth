"""Private, generated, local-only test accounts, never operate on a configured server."""
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

root = Path(os.environ["JF_TEST_ROOT"]).resolve()
origin = os.environ["JF_ORIGIN"]
u = urllib.parse.urlsplit(origin)
if not (u.scheme == "http" and u.hostname == "127.0.0.1" and u.port and not u.path and root.name.startswith("jfg-instance.") and (root/"config/network.xml").is_file()):
    raise SystemExit("fixture must be started by with-server.sh")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def api(path, method="GET", data=None, token=None, key="setup"):
    auth = f'MediaBrowser Client="GatewayFixture", Device="Ephemeral", DeviceId="fixture-{key}", Version="1"'
    if token: auth += f', Token="{token}"'
    req = urllib.request.Request(origin+path, method=method, headers={"Authorization":auth,"Content-Type":"application/json"},
                                 data=json.dumps(data).encode() if data is not None else None)
    with opener.open(req, timeout=12) as res:
        raw=res.read()
        return json.loads(raw) if raw else None

def wait(fn, seconds=100):
    end=time.monotonic()+seconds
    while True:
        try:
            v=fn()
            if v: return v
        except (urllib.error.URLError, TimeoutError, ValueError):
            pass
        if os.environ.get("JF_TEST_PID"):
            try: os.kill(int(os.environ["JF_TEST_PID"]), 0)
            except ProcessLookupError: raise RuntimeError("fixture server exited before ready") from None
        if time.monotonic() >= end: raise RuntimeError("fixture not ready before timeout")
        time.sleep(0.5)

state=wait(lambda: (d if "StartupWizardCompleted" in (d:=api("/System/Info/Public")) else None))
if state.get("Version")!="12.4.0" or state["StartupWizardCompleted"] is not False:
    raise SystemExit("refusing to alter an existing server")
pw=lambda: secrets.token_urlsafe(27)
admin={"username":"FixtureAdmin","password":pw()}
api("/Startup/User")
api("/Startup/User","POST",{"Name":admin["username"],"Password":admin["password"]})
api("/Startup/Complete","POST")
def login(ac, key): return api("/Users/AuthenticateByName","POST",{"Username":ac["username"],"Pw":ac["password"]},key=key)
a=login(admin,"setup")
at=a["AccessToken"]
def adm(path, method="GET", data=None): return api(path, method, data, at)
for lib in ["public","restricted"]:
    options={"LibraryOptions":{"EnableRealtimeMonitor":False,"EnableInternetProviders":False,"TypeOptions":[{
        "Type":"Movie","MetadataFetchers":["NoRemote"],"ImageFetchers":["NoRemote"]}]}}
    qs=urllib.parse.urlencode({"name":"Fixture "+lib.title(),"collectionType":"movies","paths":str(root/lib),"refreshLibrary":"false"})
    adm("/Library/VirtualFolders?"+qs,"POST",options)
adm("/Library/Refresh","POST")
def items():
    arr=adm("/Items?Recursive=true&IncludeItemTypes=Movie&Fields=Path")["Items"]
    by={Path(v["Path"]).parent.name:{"id":v["Id"],"name":v["Name"]} for v in arr}
    return by if "public" in by and "restricted" in by else None
movies=wait(items)
library_ids={x["Name"]:x["ItemId"] for x in adm("/Library/VirtualFolders")}
fixture={"origin":origin,"items":movies,"libraries":library_ids,"accounts":{}}
for key,all_libs in [("viewer",True),("restricted",False)]:
    account={"username":"Fixture"+key.title(),"password":pw()}
    new=adm("/Users/New","POST",{"Name":account["username"],"Password":account["password"]})
    policy=new["Policy"]
    policy.update(IsAdministrator=False,IsHidden=True,EnableAllFolders=all_libs,
                  EnabledFolders=[] if all_libs else [library_ids["Fixture Public"]],
                  EnableMediaPlayback=True,EnableContentDownloading=all_libs)
    adm("/Users/"+new["Id"]+"/Policy","POST",policy)
    auth=login(account,key)
    account.update(id=new["Id"],token=auth["AccessToken"])
    fixture["accounts"][key]=account
fixture["accounts"]["admin"]={**admin,"id":a["User"]["Id"],"token":at}
path=Path(os.environ["JF_FIXTURE"])
if path!=root/"accounts.json": raise RuntimeError("unexpected fixture path")
fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,"w") as f: json.dump(fixture,f)
print("Real Jellyfin 12.4 ready: 2 silent synthetic films, 2 non-admin accounts, isolated temporary state.",flush=True)
