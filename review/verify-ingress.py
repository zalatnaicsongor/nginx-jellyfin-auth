#!/usr/bin/env python3
"""Local synthetic connector/authority/redirect check; no Cloudflare or external traffic."""
import http.client
import http.server
import json
import os
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HOST='gateway.invalid'
CLIENT_IP='192.0.2.10'  # documentation-only test address; never contacted
TOKEN=secrets.token_hex(16)
USER=secrets.token_hex(16)


def require(ok, label):
    if not ok:
        raise AssertionError(label)


def main():
    seen=[]
    class Origin(http.server.BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            seen.append((self.path, self.headers.get('X-Forwarded-For'), self.headers.get('X-Forwarded-Proto'),self.headers.get('X-Forwarded-Host')))
            if self.path=='/Users/Me':
                b=json.dumps({'Id':USER,'Policy':{'IsDisabled':False}}).encode()
                self.send_response(200)
            elif self.path=='/System/Info':
                b=b'{"Synthetic":true}'
                self.send_response(200)
                self.send_header('Refresh','0; url=https://example.invalid/')
                self.send_header('Location','https://example.invalid/')
                self.send_header('X-Accel-Redirect','/untrusted-internal-route')
                self.send_header('Cache-Control','public, max-age=3600')
            elif self.path=='/System/Endpoint':
                b=b''; self.send_response(302)
                self.send_header('Location','https://example.invalid/')
            else:
                b=b'';self.send_response(404)
            self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0), Origin)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    root=Path(__file__).resolve().parents[1]
    try:
        with tempfile.TemporaryDirectory(prefix='jfg-independent-ingress-') as name:
            work=Path(name)
            cert=work/'fixture.crt'; key=work/'fixture.key'
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-sha256','-nodes','-days','1','-subj','/CN='+HOST,'-addext','subjectAltName=DNS:'+HOST+',IP:127.0.0.1','-keyout',str(key),'-out',str(cert)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            runtime=work/'runtime'
            site=None
            if os.environ.get("JF_TEST_IMPLEMENTATION")=="caddy":
                sys.path.insert(0,str(root/"tests"/"fixture"))
                from caddy_fixture import CaddySite
                site=CaddySite(runtime,f"http://127.0.0.1:{server.server_port}",(cert,cert,key),port,
                               site_host=HOST,public_origin="https://"+HOST,trusted_peer=True)
                site.start();proc=site.proc
                # Caddy uses an operator Caddyfile, not the NGINX-specific renderer.
                print("PASS actual Caddy trusted-peer config validated")
            else:
                render=['python3',str(root/'nginx'/'render.py'),'--origin',f'http://127.0.0.1:{server.server_port}','--listen',f'127.0.0.1:{port}','--runtime',str(runtime),'--module',os.environ['JF_NJS_MODULE'],'--tls-cert',str(cert),'--tls-key',str(key),'--public-host',HOST,'--trusted-proxy','127.0.0.1/32']
                subprocess.run(render,stdout=subprocess.DEVNULL,check=True)
                config=runtime/'nginx.conf'; before=config.read_bytes(); mode=runtime.stat().st_mode
                second=subprocess.run(render,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                require(second.returncode!=0 and config.read_bytes()==before and runtime.stat().st_mode==mode,'refuses existing populated runtime without changes')
                print('PASS renderer will not overwrite a populated runtime')
                argv=[os.environ['JF_NGINX_BIN'],'-p',str(runtime)+'/','-c',str(runtime/'nginx.conf'),'-e','stderr']
                subprocess.run(argv+['-t'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                proc=subprocess.Popen(argv,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                for _ in range(100):
                    try:
                        with socket.create_connection(('127.0.0.1',port),timeout=.1): break
                    except OSError: time.sleep(.05)
                else: raise AssertionError('local TLS fixture listening')
                context=ssl.create_default_context(cafile=str(cert))
                def request(extra, path='/System/Info'):
                    c=http.client.HTTPSConnection('127.0.0.1',port,timeout=10,context=context)
                    try:
                        c.request('GET',path,headers={'Host':HOST,'Authorization':'MediaBrowser Token="'+TOKEN+'"', **extra})
                        r=c.getresponse(); return r.status,dict((k.lower(), v) for k,v in r.getheaders()),r.read(1024)
                    finally:c.close()
                for extra in ({}, {'CF-Connecting-IP':'not-an-address'}):
                    status,_,_=request(extra)
                    require(status==403 and not seen,'missing or invalid simulated connector client address fails closed')
                print('PASS missing or invalid connector address cannot become LAN identity')
                status,h,b=request({'CF-Connecting-IP':CLIENT_IP,'X-Forwarded-For':'198.51.100.55'})
                require(status==200 and b==b'{"Synthetic":true}', 'authorized synthetic response passed')
                require(len(seen)==2 and seen[0][0]=='/Users/Me' and seen[1][0]=='/System/Info' and all(x[1:]==(CLIENT_IP,'https',HOST) for x in seen),'same authoritative address and HTTPS host for decision and forward')
                print('PASS decision and forward use the same validated client address; spoofed XFF stripped')
                require(not any(k in h for k in ('refresh','location','x-accel-redirect')) and 'no-store' in h.get('cache-control',''),'untrusted redirect/control headers and public cache policy eliminated')
                print('PASS unexpected redirect headers removed and protected responses no-store')
                status,h,_=request({'CF-Connecting-IP':CLIENT_IP},'/System/Endpoint')
                require(status==502 and 'location' not in h,'non-local upstream redirect blocked')
                print('PASS non-local upstream redirect denied')
            finally:
                if site is not None:site.stop()
                else:proc.terminate();proc.wait(timeout=10)
    finally:
        server.shutdown();server.server_close();thread.join(timeout=3)

if __name__=='__main__':
    try: main()
    except Exception as e:
        print('FAIL '+(str(e) if isinstance(e,AssertionError) else type(e).__name__))
        raise SystemExit(1) from None
