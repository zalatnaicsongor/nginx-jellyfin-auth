#!/usr/bin/env python3
"""Independent generic-route identity boundary against our own disposable gateway only."""
import http.server, json, os, re, secrets, socket, subprocess, sys, tempfile, threading, time
from pathlib import Path
from urllib.parse import urlsplit
from support import request, require, run_safely

TOKEN=secrets.token_hex(16); DISABLED=secrets.token_hex(16); SERVICE=secrets.token_hex(16)
OUTAGE=secrets.token_hex(16); MALFORMED=secrets.token_hex(16); LARGE=secrets.token_hex(16)
OTHER=secrets.token_hex(16); USER="b"*32
PAYLOAD=b"fixture-response-no-private-data"
BODY=b'{"ordinary":"fixture payload"}'

def main():
    seen=[]
    def select_token(h):
        m=re.search(r'(?:^|[ ,])Token="([a-f0-9]{32})"',h.get("Authorization",""))
        return m.group(1) if m else None
    class Origin(http.server.BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def serve(self):
            raw=self.rfile.read(int(self.headers.get("Content-Length","0")))
            token=select_token(self.headers)
            decision=self.path.lower()=="/users/me"
            seen.append((self.command,self.path,token,raw))
            if decision:
                if token==TOKEN:
                    code=200;b=json.dumps({"Id":USER,"Policy":{"IsDisabled":False}}).encode()
                elif token==DISABLED:
                    code=200;b=json.dumps({"Id":USER,"Policy":{"IsDisabled":True}}).encode()
                elif token==SERVICE:
                    code=200;b=json.dumps({"Id":"0"*32,"Policy":{"IsDisabled":False}}).encode()
                elif token==OUTAGE:
                    code=503;b=b"decision unavailable"
                elif token==MALFORMED:
                    code=200;b=b"not a user DTO"
                elif token==LARGE:
                    code=200;b=b'{"padding":"'+b'x'*530000+b'"}'
                else:
                    code=401;b=b"no user"
            else:
                code=200;b=PAYLOAD
            self.send_response(code)
            self.send_header("Content-Type","application/json" if decision else "application/octet-stream")
            self.send_header("Content-Length",str(len(b)));self.end_headers()
            if self.command!="HEAD":
                try:self.wfile.write(b)
                except (BrokenPipeError,ConnectionResetError):pass
        do_GET=do_POST=do_HEAD=do_PATCH=do_DELETE=do_PUT=do_OPTIONS=serve
    def headers(token=TOKEN):
        return {"Authorization":'MediaBrowser Token="'+token+'"'}
    def check_request(origin, path, meth="GET", h=None, body=None):
        seen.clear()
        return request(origin,path,h or {},meth,body)
    repo=Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory(prefix="jfg-generic-") as work, http.server.ThreadingHTTPServer(("127.0.0.1",0),Origin) as srv:
        thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
        p=None; caddy_site=None; previous_ca=os.environ.get('JF_GATEWAY_CA')
        try:
            root=Path(work);assets=root/"web";assets.mkdir()
            (assets/"index.html").write_text("<html>fixture</html>")
            (assets/"fixture.js").write_text("/* fixture asset */")
            with socket.socket() as sock:sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
            runtime=root/"runtime"
            if os.environ.get("JF_TEST_IMPLEMENTATION")=="caddy":
                sys.path.insert(0,str(repo/"tests"/"fixture"))
                from caddy_fixture import CaddySite,certificates
                caddy_site=CaddySite(runtime,f"http://127.0.0.1:{srv.server_port}",
                                     certificates(root),port,web_root=assets)
                caddy_site.start()
                gate=caddy_site.url;os.environ["JF_GATEWAY_CA"]=str(caddy_site.ca)
            else:
                gate=f"http://127.0.0.1:{port}";runtime=root/"runtime"
                subprocess.run([sys.executable,str(repo/"nginx/render.py"),
                  "--origin",f"http://127.0.0.1:{srv.server_port}","--listen",f"127.0.0.1:{port}","--runtime",str(runtime),
                  "--module",os.environ["JF_NJS_MODULE"],"--web-root",str(assets)],check=True,stdout=subprocess.DEVNULL)
                argv=[os.environ["JF_NGINX_BIN"],"-p",str(runtime)+"/","-c",str(runtime/"nginx.conf"),"-e","stderr"]
                subprocess.run(argv+["-t"],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                p=subprocess.Popen(argv,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                for _ in range(100):
                    require(p.poll() is None,"local test gateway exited")
                    try:
                        with socket.create_connection(("127.0.0.1",port),.1):break
                    except OSError:time.sleep(.05)
                else:raise AssertionError("gateway did not listen")
            public=[("GET","/System/Info/Public"),("GET","/System/Ping"),("POST","/System/Ping"),
                    ("GET","/GetUtcTime"),("GET","/Users/Public"),("GET","/QuickConnect/Enabled"),
                    ("GET","/Branding/Configuration"),("GET","/Branding/Css"),("GET","/Branding/Css.css"),
                    ("GET","/Branding/Splashscreen"),("POST","/Users/AuthenticateByName"),
                    ("POST","/QuickConnect/Initiate"),("GET","/QuickConnect/Connect?secret="+"d"*64),
                    ("POST","/Users/AuthenticateWithQuickConnect")]
            for method,path in public:
                s,_,b,*_=check_request(gate,path,method)
                require(s==200 and b==PAYLOAD and seen==[(method,path,None,b"")],
                        "exact audited public operation bypasses only identity check")
            print("PASS 14 exact method+path bootstrap operations including Quick Connect")
            for path,method in [("/web/fixture.js","GET"),("/web/index.html","HEAD")]:
                s,_,b,*_=check_request(gate,path,method)
                require(s==200 and not seen,"exact packaged public asset")
            print("PASS exact GET/HEAD static assets")
            for path,method in [("/System/Info/Public/fixture-extra","GET"),("/System/Info/Public","POST"),
                    ("/Users/AuthenticateByName","GET"),("/QuickConnect/Connect","POST"),
                    ("/web/unlisted.js","GET"),("/web/fixture.js","POST"),("/QuickConnect/Authorize","POST"),
                    ("/QuickConnect/Connect?secret=not-a-secret","GET"),("/System/Info/Public?Extra=fixture","GET")]:
                s,_,b,*_=check_request(gate,path,method)
                require(s in (400,401,403,404,405) and not seen and b!=PAYLOAD,
                        "public operation cannot expand beyond exact path or method")
            print("PASS no anonymous forwarding on nine adjacent path/method/query shapes")
            for meth,body in [("GET",None),("HEAD",None),("POST",BODY),("PUT",BODY),("PATCH",BODY),("DELETE",None)]:
                path="/FixtureApi/NovelRoute?Name=fixture%20value&Name=second"
                s,_,b,*_=check_request(gate,path,meth,headers(),body)
                require(s==200 and (not b if meth=="HEAD" else b==PAYLOAD),"valid user arbitrary route forwards")
                require(seen==[("GET","/Users/Me",TOKEN,b""),(meth,path,TOKEN,body or b"")],
                        "exactly one user lookup and unchanged authenticated request")
            print("PASS 6 authenticated ordinary methods on a novel route; unchanged body, query and identity; no resource lookup")
            large_body=b"fixture-upload=" + b"x"*(1024*1024)
            s,_,b,*_=check_request(gate,"/FixtureApi/Upload","POST",headers(),large_body)
            require(s==200 and b==PAYLOAD and seen==[("GET","/Users/Me",TOKEN,b""),
                    ("POST","/FixtureApi/Upload",TOKEN,large_body)],
                    "larger than old body ceiling passes intact after user check")
            print("PASS authenticated 1 MiB+ body forwarded intact using native request streaming")

            fake="f"*32
            for t,why in [(fake,"unknown token"),(DISABLED,"disabled user"),(SERVICE,"non-user credential"),
                          (OUTAGE,"validation outage"),(MALFORMED,"invalid identity JSON"),(LARGE,"out-of-bound identity JSON")]:
                s,_,b,*_=check_request(gate,"/FixtureApi/NovelRoute",h=headers(t))
                require(s in (400,401,403,502,503,504) and b!=PAYLOAD and seen==[("GET","/Users/Me",t,b"")],
                        "reject "+why+" without forwarding")
            print("PASS 6 invalid identity/outage states fail closed with one lookup and no data-plane request")
            s,_,b,*_=check_request(gate,"/FixtureApi/NovelRoute?ApiKey="+OTHER,h=headers())
            require(s in (400,401,403) and not seen and b!=PAYLOAD,"conflicting credentials rejected before origin")
            s,_,b,*_=check_request(gate,"/FixtureApi/NovelRoute",h={"X-Emby-Token":TOKEN})
            require(s in (400,401,403) and not seen and b!=PAYLOAD,"legacy-only header is not a trusted alias")
            print("PASS incompatible/conflicting explicit authorization cannot forward")
            s,_,_,*_=check_request(gate,"/Branding/Configuration",h={"Authorization":'MediaBrowser Client="Fixture", Token="null"'})
            require(s==200 and seen==[("GET","/Branding/Configuration",None,b"")],"public-only placeholder header stripped")
            s,_,b,*_=check_request(gate,"/FixtureApi/NovelRoute",h={"Authorization":'MediaBrowser Client="Fixture", Token="null"'})
            require(s in (400,401,403) and not seen and b!=PAYLOAD,"placeholder not accepted as authenticated")
            print("PASS placeholder allowed only on exact public operation")
            logs=[x for x in runtime.rglob("*") if x.is_file() and (x.suffix==".log" or x.name=="stderr")]
            require(logs and not any(t.encode() in p.read_bytes() for t in (TOKEN,OTHER,DISABLED,SERVICE,OUTAGE,MALFORMED,LARGE) for p in logs),"no fixture credential in proxy log")
            print("PASS local gateway log sinks exclude fixture credentials")
        finally:
            if caddy_site is not None:caddy_site.stop()
            if previous_ca is None:os.environ.pop('JF_GATEWAY_CA',None)
            else:os.environ['JF_GATEWAY_CA']=previous_ca
            if p is not None:p.terminate();p.wait(timeout=5)
            srv.shutdown();thread.join(timeout=3)
if __name__=="__main__":run_safely(main)
