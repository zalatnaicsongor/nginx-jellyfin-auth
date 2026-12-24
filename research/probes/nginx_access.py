#!/usr/bin/env python3
"""Lab-only architecture probe with a fake origin. Do not copy fixture trust rules into production.
Usage: python3 nginx_access.py /path/to/nginx /path/to/ngx_http_js_module.so
Binds loopback only. No authentication tokens, external servers or media are required.
"""
import http.client, http.server, json, pathlib, signal, socket, subprocess, sys, tempfile, threading, time

class Mock(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        if self.path == '/check':
            case=self.headers.get('X-Lab-Case')
            b = json.dumps({'allowed':case=='allowed','item':'fixture'}).encode()
            self.send_response(200) # deliberate: status alone does not encode the policy decision
            self.send_header('Content-Type','application/json')
        else:
            b = b'abcdefgh'
            if self.headers.get('Range')=='bytes=2-4':
                b=b[2:5]; self.send_response(206); self.send_header('Content-Range','bytes 2-4/8')
            else: self.send_response(200)
        self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)

def request(port,path,headers={}):
    c=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
    c.request('GET',path,headers=headers)
    r=c.getresponse(); out=r.status,dict(r.getheaders()),r.read()
    c.close(); return out

def main():
    nginx,mod=map(lambda p:str(pathlib.Path(p).resolve()),sys.argv[1:3])
    with tempfile.TemporaryDirectory(prefix='nginx-jf-probe-') as tmp:
        tmp=pathlib.Path(tmp)
        upstream=http.server.ThreadingHTTPServer(('127.0.0.1',0),Mock)
        threading.Thread(target=upstream.serve_forever,daemon=True).start()
        backend=upstream.server_port
        with socket.socket() as s:
            s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
        js=r"""
async function check(r) {
    try {
        if (r.uri === '/cookie') {
            let v=r.headersIn.Cookie || '';
            let m=/^__Host-probe=([0-9a-f]{48})$/.exec(v);
            if (!m || ngx.shared.labs.get(m[1])!=='fixture') return r.return(403);
            return;
        }
        let d=await r.subrequest('/check', {method:'GET',body:''});
        if(d.status!==200) return r.return(503);
        let b=JSON.parse(d.responseText);
        if(b.allowed!==true || b.item!=='fixture') return r.return(403);
        if(r.uri==='/issue') {
            let bytes=crypto.getRandomValues(new Uint8Array(24));
            let id=Buffer.from(bytes).toString('hex');
            if(!ngx.shared.labs.add(id,'fixture',1500)) return r.return(503);
            r.variables.lab_id=id;
        }
    } catch (e) { return r.return(503); }
}
function cookie(r) {
    if(r.status!==200||!r.variables.lab_id) return;
    r.headersOut['Set-Cookie']='__Host-probe='+r.variables.lab_id+'; Path=/; Secure; HttpOnly; SameSite=Strict';
}
export default {check,cookie};
"""
        (tmp/'probe.js').write_text(js)
        conf=f"""
load_module "{mod}";
worker_processes 2; daemon off; pid "{tmp}/pid";
error_log stderr crit; events {{ worker_connections 128; }}
http {{
    access_log off; client_body_temp_path "{tmp}/ct"; proxy_temp_path "{tmp}/pt";
    fastcgi_temp_path "{tmp}/ft"; uwsgi_temp_path "{tmp}/ut"; scgi_temp_path "{tmp}/st";
    js_import lab from "{tmp}/probe.js"; js_shared_dict_zone zone=labs:64k timeout=1500ms;
    js_var $lab_id;
    server {{
        listen 127.0.0.1:{port};
        location = /check {{ internal; proxy_pass_request_headers off; proxy_pass_request_body off;
            proxy_set_header Content-Length ""; proxy_set_header X-Lab-Case $http_x_lab_case;
            proxy_pass http://127.0.0.1:{backend}/check; }}
        location = /stock {{ auth_request /check; proxy_pass http://127.0.0.1:{backend}/bytes; }}
        location = /issue {{ js_access lab.check; js_header_filter lab.cookie; proxy_pass http://127.0.0.1:{backend}/bytes; }}
        location / {{ js_access lab.check; proxy_buffering off; proxy_pass http://127.0.0.1:{backend}/bytes; }}
    }}
}}
"""
        (tmp/'probe.conf').write_text(conf)
        args=[nginx,'-p',str(tmp),'-c',str(tmp/'probe.conf'),'-e','stderr']
        subprocess.run(args+['-t'],check=True)
        p=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL)
        try:
            for _ in range(50):
                if p.poll() is not None: raise RuntimeError('nginx exited')
                try: request(port,'/cookie');break
                except OSError: time.sleep(.04)
            assert request(port,'/stock',{'X-Lab-Case':'denied'})[0]==200
            assert request(port,'/js',{'X-Lab-Case':'denied'})[0]==403
            a=request(port,'/js',{'X-Lab-Case':'allowed','Range':'bytes=2-4'})
            assert (a[0],a[1].get('Content-Range'),a[2])==(206,'bytes 2-4/8',b'cde')
            assert request(port,'/cookie')[0]==403
            issued=request(port,'/issue',{'X-Lab-Case':'allowed'})[1]['Set-Cookie']
            assert 'Secure; HttpOnly; SameSite=Strict' in issued
            opaque=issued.split(';')[0]
            assert len(bytes.fromhex(opaque.split('=')[1]))==24
            assert request(port,'/cookie',{'Cookie':opaque})[0]==200
            time.sleep(1.65)
            assert request(port,'/cookie',{'Cookie':opaque})[0]==403
            print('PASS: stock status-only; njs body discrimination; streaming 206/range; opaque cookie issuance, lookup and expiry.')
        finally:
            p.send_signal(signal.SIGTERM); p.wait(timeout=5); upstream.shutdown();upstream.server_close()
if __name__=='__main__': main()
