#!/usr/bin/env python3
"""Disposable localhost transport experiment only; not a Jellyfin authorizer or compatibility test.
Usage: python3 forward_auth_smoke.py caddy|traefik /absolute/path/to/verified/binary
"""
import argparse, contextlib, http.client, os, pathlib, socket, subprocess, tempfile, threading, time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

class Backend(BaseHTTPRequestHandler):
    seen=[]
    def log_message(self,*args): pass # don't record headers or query strings
    def reply(self,status,body=b'',extra=None):
        self.send_response(status)
        for k,v in (extra or {}).items(): self.send_header(k,v)
        self.send_header('Content-Length',str(len(body))); self.end_headers()
        if self.command!='HEAD': self.wfile.write(body)
    def do_GET(self):
        if self.path.partition('?')[0]=='/_fixture/authorize':
            good=(self.headers.get('X-Synthetic-Principal')=='allowed')
            Backend.seen.append(('authorize',self.headers.get('X-Forwarded-Method'),self.headers.get('X-Forwarded-Uri')))
            self.reply(204 if good else 403); return
        Backend.seen.append(('media',self.command,self.path))
        if self.headers.get('Range')=='bytes=1-3': self.reply(206,b'123',{'Content-Range':'bytes 1-3/10','Accept-Ranges':'bytes'})
        else: self.reply(200,b'0123456789')
    do_HEAD=do_GET

def unused_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0));return s.getsockname()[1]

def exercise(name,binary):
    origin=ThreadingHTTPServer(('127.0.0.1',0),Backend); thread=threading.Thread(target=origin.serve_forever,daemon=True);thread.start();bp=origin.server_port; p=unused_port()
    def fetch(method,principal=None,ran=False):
        h={};
        if principal: h['X-Synthetic-Principal']=principal
        if ran:h['Range']='bytes=1-3'
        c=http.client.HTTPConnection('127.0.0.1',p,timeout=2)
        try:
            c.request(method,'/fixture/movie?sample=1',headers=h);r=c.getresponse();return r.status,r.read(),r.getheader('Content-Range'),r.getheader('Content-Length')
        finally: c.close()
    with tempfile.TemporaryDirectory() as d:
        d=pathlib.Path(d)
        if name=='caddy':
            cfg=d/'Caddyfile';cfg.write_text(f'''{{
    admin off
    auto_https off
    persist_config off
}}
http://127.0.0.1:{p} {{
    bind 127.0.0.1
    route {{
        forward_auth 127.0.0.1:{bp} {{
            uri /_fixture/authorize
        }}
        reverse_proxy 127.0.0.1:{bp}
    }}
}}
'''); cmd=[binary,'run','--config',str(cfg),'--adapter','caddyfile']
        else:
            cfg=d/'runtime.yml';cfg.write_text(f'''http:
  routers:
    fixture:
      entryPoints: [fixture]
      rule: PathPrefix(`/`)
      service: fixture
      middlewares: [oracle]
  middlewares:
    oracle:
      forwardAuth:
        address: http://127.0.0.1:{bp}/_fixture/authorize
        trustForwardHeader: false
        authRequestHeaders: [X-Synthetic-Principal]
        forwardBody: false
        maxResponseBodySize: 1024
  services:
    fixture:
      loadBalancer:
        servers:
          - url: http://127.0.0.1:{bp}
'''); cmd=[binary,'--entrypoints.fixture.address=127.0.0.1:'+str(p),'--providers.file.filename='+str(cfg),'--providers.file.watch=false','--global.checknewversion=false','--global.sendanonymoususage=false','--log.level=ERROR']
        env=dict(os.environ,XDG_CONFIG_HOME=str(d),XDG_DATA_HOME=str(d),HOME=str(d)); proc=subprocess.Popen(cmd,cwd=d,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True)
        try:
            ready=False
            for _ in range(120):
                if proc.poll() is not None:raise RuntimeError('proxy startup failed: '+proc.stderr.read()[:800])
                try: ready=fetch('GET','allowed')[0]==200
                except (OSError,http.client.HTTPException): pass
                if ready:break
                time.sleep(.075)
            assert ready,'proxy not ready';Backend.seen.clear()
            assert fetch('GET')[0]==403;assert fetch('GET','not-allowed')[0]==403
            assert not any(e[0]=='media' for e in Backend.seen),'denied request forwarded'
            assert fetch('GET','allowed',True)==(206,b'123','bytes 1-3/10','3')
            assert fetch('HEAD','allowed')==(200,b'',None,'10')
            assert Backend.seen.count(('authorize','HEAD','/fixture/movie?sample=1'))==1
            print(f'{name}: PASS missing/denied => 403 without media call; allowed Range => 206, exact bytes and Content-Range; HEAD => 200 length 10/no body; original method/URI preserved.')
        finally:
            proc.terminate()
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: proc.kill();proc.wait()
            origin.shutdown();origin.server_close();thread.join()

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('engine',choices=['caddy','traefik']);ap.add_argument('binary');opts=ap.parse_args();exercise(opts.engine,str(pathlib.Path(opts.binary).resolve()))
