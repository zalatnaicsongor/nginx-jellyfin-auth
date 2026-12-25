#!/usr/bin/env python3
"""Exercise the tunnel-origin trust boundary on disposable local HTTPS. No Cloudflare
account or network: synthetic client IP in RFC documentation subnet only.
Usage: trusted_peer.py /path/nginx /path/ngx_http_js_module.so
"""
import http.client,http.server,json,os,pathlib,signal,socket,ssl,subprocess,sys,tempfile,threading,time
from collections import deque
USER='a'*32; TOKEN='b'*32; HOST='jellyfin.example.test'; CLIENT='203.0.113.8'
seen=deque()
class Origin(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_GET(self):
        seen.append((self.path,self.headers.get('X-Forwarded-For'),self.headers.get('X-Forwarded-Host'),self.headers.get('Host'),self.headers.get('Authorization'),self.headers.get('CF-Connecting-IP'),self.headers.get('X-Original-URL')))
        if self.path=='/Users/Me' and self.headers.get('Authorization')=='MediaBrowser Token="'+TOKEN+'"':
            body=json.dumps({'Id':USER,'Policy':{'IsDisabled':False}}).encode()
            self.send_response(200)
        else:
            body=b'{}';self.send_response(403)
        self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
def main():
    use_caddy=os.environ.get("JF_TEST_IMPLEMENTATION")=="caddy"
    if not use_caddy:nginx,module=map(lambda p:str(pathlib.Path(p).resolve()),sys.argv[1:3])
    root=pathlib.Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory(prefix='jfg-peer-') as d:
        d=pathlib.Path(d);key=d/'key';crt=d/'cert'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-sha256','-subj','/CN='+HOST,
                        '-addext','subjectAltName=DNS:'+HOST+',IP:127.0.0.1','-keyout',str(key),'-out',str(crt)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Origin)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        r=d/'runtime'
        site=None
        if use_caddy:
            sys.path.insert(0,str(root/"tests"/"fixture"))
            from caddy_fixture import CaddySite
            site=CaddySite(r,f"http://127.0.0.1:{server.server_port}",(crt,crt,key),port,
                           site_host=HOST,public_origin="https://"+HOST,trusted_peer=True)
            site.start();process=site.proc
        else:
            subprocess.run([sys.executable,str(root/'nginx'/'render.py'),'--origin',f'http://127.0.0.1:{server.server_port}','--listen',f'127.0.0.1:{port}','--runtime',str(r),'--module',module,
                            '--tls-cert',str(crt),'--tls-key',str(key),'--public-host',HOST,'--trusted-proxy','127.0.0.1/32'],check=True)
            args=[nginx,'-p',str(r),'-c',str(r/'nginx.conf'),'-e','stderr']
            subprocess.run(args+['-t'],check=True)
            process=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL)
        context=ssl.create_default_context(cafile=str(crt))
        def req(cf):
            c=http.client.HTTPSConnection('127.0.0.1',port,timeout=4,context=context)
            c.putrequest('GET','/Users/Me',skip_host=True)
            c.putheader('Host',HOST);c.putheader('Authorization','MediaBrowser Token="'+TOKEN+'"')
            c.putheader('X-Forwarded-For','10.1.1.1');c.putheader('X-Original-URL','/not-trusted')
            for v in cf:c.putheader('CF-Connecting-IP',v)
            c.endheaders()
            try:
                reply=c.getresponse();status=reply.status;reply.read();return status
            finally:c.close()
        try:
            for _ in range(50):
                if process.poll() is not None:raise RuntimeError('gateway exited')
                try:
                    with socket.create_connection(('127.0.0.1',port),.1):break
                except OSError:time.sleep(.05)
            expected=('/Users/Me',CLIENT,HOST,HOST,'MediaBrowser Token="'+TOKEN+'"',None,None)
            assert req([CLIENT])==200
            assert list(seen)==[expected,expected], 'metadata and final forwarding differ'
            seen.clear()
            for v in ([],['not_an_address'],[CLIENT,CLIENT],['127.0.0.1']):
                assert req(v)==403 and not seen
            print('PASS trusted exact peer: validated identical forwarded address, caller spoof stripped, missing/invalid/duplicate/peer-as-client denied')
        finally:
            if site is not None:site.stop()
            else:process.send_signal(signal.SIGTERM);process.wait(timeout=5)
            server.shutdown();server.server_close()
if __name__=='__main__':main()
