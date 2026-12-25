#!/usr/bin/env python3
"""Model a decision outage while the data plane remains available. No non-fixture requests."""
import http.server, os, subprocess, sys, threading
from pathlib import Path
from support import auth, load, request, require, run_safely, stream

marker=b"PRIVATE_SYNTHETIC_MEDIA_SHOULD_NOT_BE_FORWARDED"
def main():
    _, f=load()
    path=stream(f["items"]["public"])
    if sys.argv[1:]==["worker"]:
        st, _, b, *_=request(os.environ["JF_GATEWAY"],path,auth(f["accounts"]["viewer"]))
        require(st in (401,403,502,503,504) and marker not in b,"validation outage did not safely deny")
        return
    class Stub(http.server.BaseHTTPRequestHandler):
        def log_message(self,*a): pass
        def do_GET(self):
            if self.path.split("?",1)[0].lower().startswith("/videos/"):
                self.server.media += 1
                status, b = 200, marker
            else:
                self.server.decisions += 1
                status, b = 503, b'validation unavailable'
            self.send_response(status);self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
    with http.server.ThreadingHTTPServer(("127.0.0.1",0),Stub) as srv:
        srv.media=srv.decisions=0
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        stub=f"http://127.0.0.1:{srv.server_port}"
        require(request(stub,path)[2]==marker, "outage control: media is available")
        srv.media=0
        repo=Path(__file__).resolve().parents[2]
        try:
            wrapper="with-caddy.sh" if os.environ.get("JF_TEST_IMPLEMENTATION")=="caddy" else "with-gateway.sh"
            subprocess.run([str(repo/"tests/fixture"/wrapper),sys.executable,__file__,"worker"],
                           check=True,env={**os.environ,"JF_TEST_DECISION_FIXTURE_ORIGIN":stub})
            require(srv.decisions > 0 and srv.media==0,"decision must be consulted; media must not be forwarded")
            print("PASS validation outage denied; available media origin received zero requests")
        finally: srv.shutdown()

if __name__=="__main__": run_safely(main)
