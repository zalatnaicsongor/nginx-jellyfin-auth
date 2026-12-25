#!/usr/bin/env python3
"""Evaluate stock NGINX auth_request for identity-only, against disposable Jellyfin.
Run INSIDE tests/fixture/with-server.sh. This proof is deliberately not a deployable
configuration and uses fixture sessions only. No raw bearer or response data printed.
"""
import http.client,json,os,pathlib,signal,socket,subprocess,tempfile,time
def main():
    root=pathlib.Path(os.environ['JF_TEST_ROOT'])
    fixture=json.loads(pathlib.Path(os.environ['JF_FIXTURE']).read_text())
    origin=fixture['origin'];assert origin==os.environ['JF_ORIGIN'] and origin.startswith('http://127.0.0.1:')
    own=fixture['accounts']['viewer'];rival=fixture['accounts']['restricted']
    with tempfile.TemporaryDirectory(prefix='bare-auth-',dir=root) as run:
        cfg=pathlib.Path(run)/'nginx.conf'
        with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        cfg.write_text(f'''
daemon off; pid "{run}/pid"; error_log /dev/null emerg; events {{ worker_connections 128; }}
http {{
    access_log off; client_body_temp_path "{run}/ct"; proxy_temp_path "{run}/pt";
    fastcgi_temp_path "{run}/ft"; uwsgi_temp_path "{run}/ut"; scgi_temp_path "{run}/st";
    server {{
        listen 127.0.0.1:{port};
        location / {{
            set $original_args $args;
            auth_request /_auth_identity;
            proxy_pass {origin};
        }}
        location = /_auth_identity {{
            internal; proxy_pass_request_body off; proxy_set_header Content-Length "";
            proxy_pass {origin}/Users/Me?$original_args;
        }}
    }}
}}
''')
        args=[os.environ['JF_NGINX_BIN'],'-p',run,'-c',str(cfg),'-e','stderr']
        subprocess.run(args+['-t'],check=True)
        p=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL)
        def req(path,token=None):
            c=http.client.HTTPConnection('127.0.0.1',port,timeout=5)
            h={'Authorization':'MediaBrowser Token="'+token+'"'} if token else {}
            try:
                c.request('GET',path,headers=h);r=c.getresponse();return r.status,dict(r.getheaders()),r.read()
            finally:c.close()
        try:
            for _ in range(50):
                if p.poll() is not None:raise RuntimeError('bare proxy exited')
                try:
                    with socket.create_connection(('127.0.0.1',port),.1):break
                except OSError:time.sleep(.05)
            for path,token in (('/Users/Me',own['token']),('/Users/Me?ApiKey='+own['token'],None)):
                status,_,body=req(path,token)
                assert status==200 and json.loads(body)['Id']==own['id']
            print('PASS plain auth_request validates header and query user sessions against real /Users/Me.')
            assert req('/Users/Me')[0] in (401,403)
            print('PASS plain auth_request denies missing credentials.')
            status,headers,body=req('/Users/Me?ApiKey='+rival['token'],own['token'])
            assert status==200 and json.loads(body)['Id']==own['id']
            print('OBSERVED plain raw delegation accepts mixed valid principals under upstream precedence; does not reject the requested conflicting carriers.')
            item=fixture['items']['public']['id']
            assert req('/Items/'+item+'/Images/Primary')[0] in (401,403)
            assert 'Set-Cookie' not in headers
            print('OBSERVED no ordinary browser artwork authorization bridge in bare status-only config; tokenless image denied.')
        finally:
            p.send_signal(signal.SIGTERM);p.wait(timeout=5)
if __name__=='__main__':main()
