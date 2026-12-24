#!/usr/bin/env python3
"""Positive synthetic HLS contract; permit only descendants issued by the local gateway."""
import json, os, re
from urllib.parse import urljoin, urlsplit, parse_qsl, urlencode
from support import auth, load, loopback, request, require, run_safely

def main():
    _,f=load(); gate=os.environ["JF_GATEWAY"]; loopback(gate)
    require(f["origin"]!=gate,"gateway listener required")
    owner=f["accounts"]["viewer"]; other=f["accounts"]["restricted"]; item=f["items"]["public"]["id"]
    def urlpath(parent,url):
        parsed=urlsplit(urljoin(gate+parent,url)); g=urlsplit(gate)
        require((parsed.scheme,parsed.netloc)==(g.scheme,g.netloc) and not parsed.fragment,
                "HLS child must remain on exact fixture origin")
        return parsed.path+("?"+parsed.query if parsed.query else "")
    def get(path,label):
        print("Checking HLS "+label,flush=True)
        status,_,data,*_=request(gate,path,timeout=60)
        require(status==200 and data,"authorized generated "+label+" fetch")
        return data
    def media_uri(text):
        return next(x.strip() for x in text.splitlines() if x.strip() and not x.startswith("#"))
    # Make the denial control meaningful: the other user has an independently valid
    # identity and may read this SAME film via the authorized direct-play route.
    require(request(gate,"/Users/Me",auth(other))[0]==200,"alternate fixture principal remains authenticated")
    from support import stream
    require(request(gate,stream(f["items"]["public"]),{**auth(other),"Range":"bytes=0-127"})[0]==206,
            "alternate fixture principal may play this film")
    for container in ("ts","mp4"):
        req={"EnableDirectPlay":False,"EnableDirectStream":False,"EnableTranscoding":True,"DeviceProfile":{
            "Name":"fixture-browser","MaxStreamingBitrate":5000000,"DirectPlayProfiles":[],
            "TranscodingProfiles":[{"Container":container,"Type":"Video","VideoCodec":"h264","AudioCodec":"aac,opus,flac" if container=="mp4" else "aac",
            "Protocol":"hls","Context":"Streaming","MinSegments":1,"SegmentLength":3}],
            "CodecProfiles":[],"ContainerProfiles":[],"SubtitleProfiles":[]}}
        print("Checking "+container+" PlaybackInfo",flush=True)
        status,_,data,*_=request(gate,f"/Items/{item}/PlaybackInfo",{**auth(owner),"Content-Type":"application/json"},
                                 "POST",json.dumps(req).encode(),timeout=60)
        require(status==200,"authenticated playback decision")
        info=json.loads(data); src=next((s for s in info.get("MediaSources",[]) if s.get("TranscodingUrl")),None)
        require(src is not None and info.get("PlaySessionId") and not info.get("ErrorCode"),"upstream issued HLS rendition")
        master=urlpath("/",src["TranscodingUrl"]); master_text=get(master,"master").decode()
        require(master_text.startswith("#EXTM3U"),"master format")
        variant=urlpath(master,media_uri(master_text)); variant_text=get(variant,"variant").decode()
        require(variant_text.startswith("#EXTM3U"),"variant format")
        init_count=0
        for line in variant_text.splitlines():
            if line.startswith("#EXT-X-MAP:"):
                m=re.search(r'(?:^|[:,])URI="([^"]+)"',line)
                require(m is not None,"init map URI present")
                get(urlpath(variant,m.group(1)),"init");init_count+=1
        segment=urlpath(variant,media_uri(variant_text))
        require(len(get(segment,"segment"))>32,"non-empty media segment")
        if container=="mp4": require(init_count>0,"fMP4 carries initialization bytes")
        u=urlsplit(segment); qp=parse_qsl(u.query,keep_blank_values=True)
        tokens=[k for k,v in qp if k.lower() in ("apikey","api_key") and v==owner["token"]]
        require(len(tokens)==1,"one observed session credential on selected generated HLS segment")
        for mode in ("none","other"):
            ps=[(k,v) for k,v in qp if k!=tokens[0]]
            if mode=="other": ps.append((tokens[0],other["token"]))
            denied=request(gate,u.path+"?"+urlencode(ps))
            require(denied[0] in (400,401,403,404) and not denied[1].get("content-range"),
                    "missing or different principal rejected on same issued segment")
        master_args={k.lower():v for k,v in parse_qsl(urlsplit(master).query)}
        dev=master_args.get("deviceid")
        require(bool(dev),"generated transcoding session records one device")
        job={"PlaySessionId":info["PlaySessionId"],"DeviceId":dev}
        def cleanup(args,who=owner):
            return request(gate,"/Videos/ActiveEncodings?"+urlencode(args),auth(who),"DELETE",timeout=20)[0]
        require(cleanup({"DeviceId":dev}) in (400,401,403,404),"device-only cleanup not allowed")
        require(cleanup({**job,"DeviceId":dev+"-other"}) in (400,401,403,404),"unrelated device cannot stop job")
        require(cleanup(job,other) in (400,401,403,404),"other valid user cannot stop job")
        require(cleanup(job)==204,"owner of exact issued encoding job can end it")
        print(f"PASS owner-bound {container} cleanup; device-only, wrong-device and other-user requests denied")
        print(f"PASS {container} server-issued HLS: master, variant, {init_count} init map(s), real segment; anonymous + wrong-session denial")

if __name__=="__main__":run_safely(main)
