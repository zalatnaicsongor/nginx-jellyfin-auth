"""Follow one authenticated synthetic VOD chain selected by Jellyfin. No credential values in output."""
import json, os, re, uuid, urllib.parse as u, urllib.request as req
from pathlib import Path
f=json.loads(Path(os.environ["JF_FIXTURE"]).read_text())
origin=os.environ["JF_ORIGIN"]
assert origin==f["origin"] and origin.startswith("http://127.0.0.1:")
user=f["accounts"]["viewer"]; token=user["token"]; item=f["items"]["public"]["id"]
op=req.build_opener(req.ProxyHandler({}))
def fetch(url, body=None):
    if not url.startswith(origin+"/"): raise ValueError("foreign URL")
    headers={"Content-Type":"application/json"}
    if body is not None: headers["Authorization"]='MediaBrowser Token="'+token+'"'
    else: assert u.parse_qs(u.urlsplit(url).query).get("ApiKey")==[token], "expected issued user credential"
    r=req.Request(url,method="POST" if body is not None else "GET",
      data=json.dumps(body).encode() if body is not None else None,
      headers=headers)
    try:
        with op.open(r,timeout=45) as resp: return resp.read(1024*1024)
    except Exception as e: raise RuntimeError(f"request failed ({getattr(e,'code',type(e).__name__)})") from None
def check(url,label):
    p=u.urlsplit(url)
    q={k.lower():v[0] for k,v in u.parse_qs(p.query).items()}
    shape=re.sub(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}|[a-fA-F0-9]{32}","{id}",p.path)
    assert uuid.UUID(p.path.split("/")[2]).hex == uuid.UUID(item).hex
    assert q.get("playsessionid")==session and q.get("mediasourceid")==source["Id"] and q.get("apikey")==token
    if label=="master": first_query.clear(); first_query.update(q)
    else: print(label,"changed or added parameters:",",".join(sorted(k for k in set(q)|set(first_query) if q.get(k)!=first_query.get(k))),flush=True)
    print(label,shape,"query fields:",",".join(sorted(q)),"sessionMatches:",q.get("playsessionid")==session,"itemMatches:",True,"sourceMatches:",q.get("mediasourceid")==source["Id"],"tokenMatches:",q.get("apikey")==token,flush=True)
def child(url,body):
    line=next(l.strip() for l in body.decode().splitlines() if l.strip() and not l.startswith("#"))
    return u.urljoin(url,line)
first_query={}
for container in ("ts","mp4"):
    body={"EnableDirectPlay":False,"EnableDirectStream":False,"EnableTranscoding":True,"DeviceProfile":{
       "Name":"fixture-browser","MaxStreamingBitrate":5000000,"DirectPlayProfiles":[],
       "TranscodingProfiles":[{"Container":container,"Type":"Video","VideoCodec":"h264","AudioCodec":"aac","Protocol":"hls","Context":"Streaming","MinSegments":1,"SegmentLength":3}],
       "CodecProfiles":[],"ContainerProfiles":[],"SubtitleProfiles":[]}}
    info=json.loads(fetch(origin+"/Items/"+item+"/PlaybackInfo",body))
    source=info["MediaSources"][0]; session=info["PlaySessionId"]; path=source.get("TranscodingUrl")
    if not path: raise AssertionError("Jellyfin did not issue transcoding URL")
    master=u.urljoin(origin,path); check(master,"master"); manifest=fetch(master); assert manifest.startswith(b"#EXTM3U")
    variant=child(master,manifest); check(variant,"variant"); playlist=fetch(variant); assert playlist.startswith(b"#EXTM3U")
    for line in playlist.decode().splitlines():
        if line.startswith("#EXT-X-MAP:"):
            m=re.search(r'URI="([^"]+)"',line)
            assert m
            init=u.urljoin(variant,m.group(1)); check(init,"init"); assert fetch(init)
    segment=child(variant,playlist); check(segment,"segment"); b=fetch(segment); assert b
    print("PASS authenticated "+container+" HLS; segment bytes:",len(b))
