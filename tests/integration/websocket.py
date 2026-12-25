#!/usr/bin/env python3
"""Real pinned Jellyfin socket upgrade, not a native-client device claim."""
import base64, hashlib, http.client, os, ssl
from urllib.parse import urlencode
from support import auth,load,loopback,request,require,run_safely
def main():
    _,f=load();base=os.environ["JF_GATEWAY"];u=loopback(base)
    viewer=f["accounts"]["viewer"]
    wskey=base64.b64encode(os.urandom(16)).decode()
    headers={"Upgrade":"websocket","Connection":"Upgrade","Sec-WebSocket-Key":wskey,"Sec-WebSocket-Version":"13"}
    path="/socket?"+urlencode({"ApiKey":viewer["token"],"DeviceId":"identity-fixture"})
    c=http.client.HTTPSConnection(u.hostname,u.port,timeout=8,context=ssl.create_default_context(cafile=os.environ["JF_GATEWAY_CA"])) if u.scheme=="https" else http.client.HTTPConnection(u.hostname,u.port,timeout=8)
    try:
        c.request("GET",path,headers=headers)
        r=c.getresponse()
        accept=base64.b64encode(hashlib.sha1((wskey+"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        require(r.status==101 and r.getheader("Sec-WebSocket-Accept")==accept,"valid actual user receives authenticated WebSocket upgrade")
    finally:c.close()
    status,_,_,*_=request(base,"/socket?DeviceId=identity-fixture",headers)
    require(status in (400,401,403,404),"anonymous WebSocket upgrade denied")
    status,_,_,*_=request(base,"/socket?"+urlencode({"ApiKey":"0"*32,"DeviceId":"identity-fixture"}),headers)
    require(status in (400,401,403,404),"invalid WebSocket upgrade denied")
    print("PASS real Jellyfin valid-user WebSocket 101 with correct handshake; anonymous and fake tokens denied")
if __name__=="__main__":run_safely(main)
