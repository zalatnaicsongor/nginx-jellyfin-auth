#!/usr/bin/env python3
"""Real pinned Jellyfin Quick Connect protocol; only the disposable user's approved request."""
import json, os, re, secrets
from urllib.parse import urlencode
from support import auth,load,request,require,run_safely,stream
def main():
    root,f=load();gate=os.environ["JF_GATEWAY"];viewer=f["accounts"]["viewer"]
    h={"Authorization":'MediaBrowser Client="FixtureQuickConnect", Device="Synthetic TV", DeviceId="qc-'+secrets.token_hex(8)+'", Version="1"'}
    def exchange(secret):
        return request(gate,"/Users/AuthenticateWithQuickConnect",{**h,"Content-Type":"application/json"},"POST",json.dumps({"Secret":secret}).encode())
    st,_,raw,*_=request(gate,"/QuickConnect/Enabled")
    require(st==200 and json.loads(raw) is True,"fixture Quick Connect enabled")
    def begin():
        st,_,raw,*_=request(gate,"/QuickConnect/Initiate",h,"POST")
        require(st==200,"ordinary unauthenticated device initiates Quick Connect")
        data=json.loads(raw)
        require(re.fullmatch(r"[a-fA-F0-9]{64}",data.get("Secret","")) and isinstance(data.get("Code"),str),"real Quick Connect secret and code returned")
        return data
    unapproved=begin()
    require(exchange(unapproved["Secret"])[0] in (400,401,403,404),"unapproved secret cannot create user session")
    q=begin(); poll="/QuickConnect/Connect?"+urlencode({"secret":q["Secret"]})
    st,_,raw,*_=request(gate,poll,h)
    require(st==200 and json.loads(raw).get("Authenticated") is False,"pending device poll")
    approve="/QuickConnect/Authorize?"+urlencode({"code":q["Code"]})
    require(request(gate,approve,h,"POST")[0] in (400,401,403,404),"authentication required for approving device")
    st,_,raw,*_=request(gate,approve,auth(viewer),"POST")
    require(st==200 and json.loads(raw) is True,"actual user authorizes fixture device")
    st,_,raw,*_=request(gate,poll,h)
    require(st==200 and json.loads(raw).get("Authenticated") is True,"approved device poll")
    st,_,raw,*_=exchange(q["Secret"])
    require(st==200,"authorized Quick Connect exchange returns user session")
    account={"token":json.loads(raw)["AccessToken"]}
    st,_,raw,*_=request(gate,"/Users/Me",auth(account))
    require(st==200 and json.loads(raw)["Id"]==viewer["id"],"new session belongs to approving fixture user")
    require(request(gate,stream(f["items"]["public"]),{**auth(account),"Range":"bytes=0-127"})[0]==206,"new session can play ordinary fixture")
    require(exchange("0"*64)[0] in (400,401,403,404),"unknown secret cannot create session")
    from pathlib import Path
    rt=Path(os.environ["JF_GATEWAY_RUNTIME"]).resolve()
    require(rt.is_relative_to(root),"fixture log scope")
    vals=[q["Secret"],unapproved["Secret"],account["token"]]
    require(not any(v.encode() in p.read_bytes() for v in vals for p in rt.rglob("*")
                    if p.is_file() and (p.suffix==".log" or p.name=="stderr")),"Quick Connect secret/token not in gateway logs")
    print("PASS real Quick Connect initiate/pending poll/verified user approval/approved poll/exchange/user session/range; unapproved, unknown and anonymous authorization denied")
if __name__=="__main__":run_safely(main)
