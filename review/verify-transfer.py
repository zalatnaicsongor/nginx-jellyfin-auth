#!/usr/bin/env python3
"""Positive synthetic direct-transfer matrix, comparing the local authenticated origin to its gateway."""
import http.client, os, ssl, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tests"/"integration"))
from support import auth, load, loopback, request, require, run_safely, stream

def main():
    root,f=load()
    gate=os.environ['JF_GATEWAY'];u=loopback(gate)
    require(f['origin']!=gate and u.scheme=='https',"independent fixture TLS gateway required")
    item=f['items']['public'];account=f['accounts']['viewer'];path=stream(item);hdr=auth(account)
    disk=next((root/"public").glob("*.mp4")).read_bytes();n=len(disk)
    require(1<<20<n<32<<20,"use large synthetic fixture via JF_BENCH_MEDIA=1")
    def check(method,extra,label):
        responses=[request(base,path,{**hdr,**extra},method,max_bytes=32<<20) for base in (f['origin'],gate)]
        a,b=responses
        require(a[0]==b[0],label+' status compared to origin')
        require(a[2]==b[2],label+' body compared to origin')
        for k in ('content-range','etag','last-modified','accept-ranges'):
            require(a[1].get(k)==b[1].get(k),label+' representation headers compared to origin')
        # A proxy may legally convert chunked to close/length framing: don't require identical wire framing.
        print(f'PASS {label}: {b[0]}, {len(b[2])} response body bytes',flush=True)
        return b
    r=check('GET',{},'full GET');require(r[0]==200 and r[2]==disk,'entire representation equals generated file')
    h=check('HEAD',{},'HEAD');require(not h[2] and int(h[1]['content-length'])==n,'HEAD representation length')
    r=check('GET',{'Range':'bytes=-113'},'suffix range');require(r[0]==206 and r[2]==disk[-113:],'suffix bytes')
    r=check('GET',{'Range':'bytes='+str(n-563)+'-'},'open-ended range');require(r[0]==206 and r[2]==disk[-563:],'open-ended bytes')
    r=check('HEAD',{'Range':'bytes=0-127'},'HEAD range');require(not r[2],'no body on range HEAD')
    r=check('GET',{'Range':'bytes='+str(n+1000)+'-'},'unsatisfiable range')
    require(r[0]==416,'origin-compatible unsatisfiable range')
    if h[1].get('etag'):
        r=check('GET',{'If-None-Match':h[1]['etag']},'If-None-Match');require(r[0]==304 and not r[2],'ETag conditional')
    if h[1].get('last-modified'):
        check('GET',{'If-Modified-Since':h[1]['last-modified']},'If-Modified-Since')
        check('GET',{'Range':'bytes=0-63','If-Range':h[1]['last-modified']},'matching If-Range')
        check('GET',{'Range':'bytes=0-63','If-Range':'Sun, 06 Nov 1994 08:49:37 GMT'},'stale If-Range')
    c=http.client.HTTPSConnection(u.hostname,u.port,timeout=10,context=ssl.create_default_context(cafile=os.environ['JF_GATEWAY_CA']))
    try:
        c.request('GET',path,headers=hdr);resp=c.getresponse()
        require(resp.status==200 and resp.read(65536)==disk[:65536],'partial streaming read before client abort')
    finally:c.close()
    r=check('GET',{'Range':'bytes=65536-131071'},'reconnect after client abort')
    require(r[0]==206 and r[2]==disk[65536:131072],'reconnected next bytes')
    print('PASS direct transfer: exact silent fixture data and native conditional/range semantics',flush=True)

if __name__=='__main__':run_safely(main)
