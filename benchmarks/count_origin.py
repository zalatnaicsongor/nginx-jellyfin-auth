#!/usr/bin/env python3
"""Separate count-only measurement. Never logs paths or credentials; never used for timing.
A loopback test observer forwards ONLY three read-only fixture operations on an already seeded
ephemeral server. The baseline and gateway use the SAME observation path.
"""
import collections, http.client, http.server, json, os, re, subprocess, sys, threading
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tests"/"integration"))
from support import auth, load, loopback, request, require, run_safely, stream

def main():
    _,f=load(); repo=Path(__file__).resolve().parents[1]
    if sys.argv[1:]==["worker"]:
        base=os.environ["JF_BASELINE"]; gate=os.environ["JF_GATEWAY"]
        path=stream(f["items"]["public"]); head={**auth(f["accounts"]["viewer"]),"Range":"bytes=0-63"}
        # Tell the ephemeral local test observer explicitly where the boundary falls.
        control=os.environ["JF_TEST_DECISION_FIXTURE_ORIGIN"]
        for name,origin in [("baseline",base),("gateway",gate)]:
            require(request(control,"/fixture-metric-"+name)[0]==204,"metric switch")
            for _ in range(5):
                st,_,data,*_=request(origin,path,head)
                require(st==206 and len(data)==64,"counted fixture request denied")
        return
    original=loopback(f["origin"]); cases={k:collections.Counter() for k in ("baseline","gateway")}
    class Observer(http.server.BaseHTTPRequestHandler):
        def log_message(self,*a): pass
        def do_GET(self):
            if self.path in ("/fixture-metric-baseline","/fixture-metric-gateway"):
                self.server.phase=self.path.rsplit("-",1)[1]
                self.send_response(204);self.end_headers();return
            p=urlsplit(self.path).path.lower()
            if p=="/users/me": key="current_user_lookup"
            elif re.fullmatch(r"/items/[a-f0-9-]+",p): key="item_lookup"
            elif re.fullmatch(r"/videos/[a-f0-9-]+/stream\.mp4",p): key="media"
            else:
                self.send_error(404);return
            cases[self.server.phase][key]+=1
            con=http.client.HTTPConnection(original.hostname,original.port,timeout=10)
            try:
                allowed={k:v for k,v in self.headers.items() if k.lower() in ("authorization","range","accept","accept-encoding")}
                con.request("GET",self.path,headers=allowed);r=con.getresponse()
                data=r.read(1<<20);self.send_response(r.status)
                for k,v in r.getheaders():
                    if k.lower() in ("content-range","content-type","cache-control"):self.send_header(k,v)
                self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
            finally: con.close()
    with http.server.ThreadingHTTPServer(("127.0.0.1",0),Observer) as s:
        s.phase="baseline";threading.Thread(target=s.serve_forever,daemon=True).start()
        try:
            subprocess.run([str(repo/"tests/fixture/with-gateway.sh"),sys.executable,__file__,"worker"],
                                env={**os.environ,"JF_TEST_DECISION_FIXTURE_ORIGIN":f"http://127.0.0.1:{s.server_port}"},check=True)
            require(all(cases[k]["media"]==5 for k in cases),"expected all media reads at observer")
            print(json.dumps({k:dict(v) for k,v in cases.items()},sort_keys=True))
        finally:s.shutdown()

if __name__=="__main__":run_safely(main)
