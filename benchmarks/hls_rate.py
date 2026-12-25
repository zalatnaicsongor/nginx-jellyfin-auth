#!/usr/bin/env python3
"""Warm authenticated HLS-part request rate on real TS media, not transcoder FPS."""
import concurrent.futures, json, os, sys, time
from pathlib import Path
from urllib.parse import urljoin,urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tests"/"integration"))
from support import auth,load,loopback,request,require,run_safely

def main():
    _,f=load(); user=f["accounts"]["viewer"];item=f["items"]["public"]["id"]
    urls={"baseline":os.environ["JF_BASELINE"]}
    if os.environ.get("JF_STRICT_GATEWAY"):urls["strict_gateway"]=os.environ["JF_STRICT_GATEWAY"]
    if os.getenv("JF_NGINX_GATEWAY"):urls["nginx_gateway"]=os.environ["JF_NGINX_GATEWAY"]
    urls["gateway"]=os.environ["JF_GATEWAY"]
    def child(base,parent,ref):
        u=urlsplit(urljoin(base+parent,ref));o=loopback(base)
        require((u.scheme,u.netloc)==(o.scheme,o.netloc),"HLS benchmark child origin mismatch")
        return u.path+("?"+u.query if u.query else "")
    def children(text):return [x.strip() for x in text.splitlines() if x.strip() and not x.startswith("#")]
    payload={"EnableDirectPlay":False,"EnableDirectStream":False,"EnableTranscoding":True,"DeviceProfile":{
        "Name":"fixture-browser","MaxStreamingBitrate":5000000,"DirectPlayProfiles":[],
        "TranscodingProfiles":[{"Container":"ts","Type":"Video","VideoCodec":"h264","AudioCodec":"aac",
           "Protocol":"hls","Context":"Streaming","MinSegments":1,"SegmentLength":3}],
        "CodecProfiles":[],"ContainerProfiles":[],"SubtitleProfiles":[]}}
    selected={}
    for name,base in urls.items():
        st,_,raw,*_=request(base,f"/Items/{item}/PlaybackInfo",{**auth(user),"Content-Type":"application/json"},
                            "POST",json.dumps(payload).encode(),timeout=60)
        require(st==200,"HLS benchmark decision denied: "+name)
        source=next(s for s in json.loads(raw)["MediaSources"] if s.get("TranscodingUrl"))
        mp=child(base,"/",source["TranscodingUrl"])
        def media(path):
            st,_,raw,*_=request(base,path,timeout=60)
            require(st==200 and raw, "HLS benchmark cannot fetch "+name+" resource")
            return raw
        var=child(base,mp,children(media(mp).decode())[0])
        segs=[child(base,var,s) for s in children(media(var).decode())[:5]]
        require(bool(segs),"HLS benchmark missing parts")
        for seg in segs: media(seg)
        selected[name]=segs
    totals={k:dict(requests=0,bytes=0,seconds=0.) for k in urls}
    for order in (list(urls),list(reversed(urls))):
        for name in order:
            paths=selected[name]; base=urls[name];tic=time.perf_counter()
            def one(i):
                st,_,raw,*_=request(base,paths[i%len(paths)],timeout=30)
                require(st==200 and raw,"warm HLS benchmark denied")
                return len(raw)
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                sizes=list(pool.map(one,range(12)))
            t=totals[name];t["seconds"]+=time.perf_counter()-tic;t["requests"]+=len(sizes);t["bytes"]+=sum(sizes)
    for name,t in totals.items():
        t["rate_per_second"]=round(t["requests"]/t["seconds"],2);t["seconds"]=round(t["seconds"],3)
    print(json.dumps({"format":"TS","workers":2,"requests_on_prepared_parts":totals},sort_keys=True))
if __name__=="__main__":run_safely(main)
