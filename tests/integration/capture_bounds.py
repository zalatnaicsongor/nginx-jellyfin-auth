#!/usr/bin/env python3
"""Real NGINX+njs metadata observer, synthetic origin only. Demonstrates fail-closed
state for malformed/oversize/fragmented/incomplete metadata while preserving wire
bytes. Uses no real user, media, token, or external server.
Usage: capture_bounds.py /path/nginx /path/ngx_http_js_module.so
"""
import gzip, http.client, http.server, json, pathlib, signal, socket, subprocess, sys, tempfile, threading, time

ITEM='a'*32; USER='b'*32; TOKEN='c'*32
SOURCE={"Id":ITEM,"Path":"/fixture/silent.mp4","Type":"Default","Protocol":"File","VideoType":"VideoFile","IsRemote":False,"IsInfiniteStream":False,"RequiresOpening":False,"RequiresClosing":False,"SupportsDirectPlay":True,"SupportsDirectStream":True,"SupportsTranscoding":True}
DTO={"Id":ITEM,"MediaType":"Video","CanDownload":True,"PlayAccess":"Full","MediaSources":[SOURCE]}
ME={"Id":USER,"Policy":{"IsDisabled":False,"EnableMediaPlayback":True,"EnablePlaybackRemuxing":True,"EnableAudioPlaybackTranscoding":True,"EnableVideoPlaybackTranscoding":True}}
MODES=('valid','dupe','large','fragmented','encoded','truncated','negative')
def session(mode): return ('0'*(32-1))+str(MODES.index(mode)+1)
def url(mode):
    return '/Videos/'+ITEM+'/master.m3u8?MediaSourceId='+ITEM+'&PlaySessionId='+session(mode)+'&SegmentContainer=mp4&DeviceId=fixturedevice&ApiKey='+TOKEN
def body_for(mode):
    x={"PlaySessionId":session(mode),"MediaSources":[{**SOURCE,"TranscodingUrl":url(mode),"Name":"silent visual 💾"}]}
    if mode=='large':x['padding']='x'*530000
    if mode=='fragmented':x['padding']='x'*260000
    if mode=='negative':x['ErrorCode']='NotAllowed'
    b=json.dumps(x,ensure_ascii=False,separators=(',',':')).encode()
    if mode=='dupe':b=b[:-1]+b',"PLaySessionId":"'+session(mode).encode()+b'"}'
    if mode=='encoded':b=gzip.compress(b,mtime=0)
    return b
class Origin(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def output(self,status,body,ctype='application/json',enc=None,extra=0,mode=None):
        self.send_response(status);self.send_header('Content-Type',ctype)
        self.send_header('Content-Length',str(len(body)+extra))
        if enc:self.send_header('Content-Encoding',enc)
        self.end_headers()
        if mode=='valid':
            # Split the actual multibyte UTF-8 string across TCP writes.
            p=body.index('💾'.encode())+2; sizes=(body[:p],body[p:])
        elif mode=='fragmented':
            sizes=(body[i:i+4096] for i in range(0,len(body),4096))
        else:sizes=(body,)
        try:
            for chunk in sizes:
                self.wfile.write(chunk); self.wfile.flush()
                if mode in ('valid','fragmented'):time.sleep(.02)
        except (BrokenPipeError,ConnectionResetError):pass
    def do_GET(self):
        if self.path=='/Users/Me' and self.headers.get('Authorization')=='MediaBrowser Token="'+TOKEN+'"':
            return self.output(200,json.dumps(ME).encode())
        if self.path=='/Items/'+ITEM+'?Fields=MediaSources,MediaStreams' and self.headers.get('Authorization')=='MediaBrowser Token="'+TOKEN+'"':
            return self.output(200,json.dumps(DTO).encode())
        if self.path.startswith('/Videos/'+ITEM+'/master.m3u8?'):
            return self.output(200,b'#EXTM3U\n# fixture only\n','application/vnd.apple.mpegurl')
        return self.output(404,b'{}')
    def do_DELETE(self):
        if self.path.startswith('/Videos/ActiveEncodings?'):
            return self.output(204,b'')
        return self.output(404,b'{}')
    def do_POST(self):
        if self.path!='/Items/'+ITEM+'/PlaybackInfo':
            return self.output(404,b'{}')
        mode=json.loads(self.rfile.read(int(self.headers['Content-Length'])))['DeviceProfile']['Name']
        self.output(200,body_for(mode),enc='gzip' if mode=='encoded' else None,extra=1 if mode=='truncated' else 0,mode=mode)
def req(port,path,method='GET',body=None):
    c=http.client.HTTPConnection('127.0.0.1',port,timeout=8)
    h={'Authorization':'MediaBrowser Token="'+TOKEN+'"'}
    if body is not None:h['Content-Type']='application/json'
    c.request(method,path,body,h)
    r=c.getresponse()
    try: result=r.status,r.read()
    finally:c.close()
    return result
def main():
    nginx,module=map(lambda p:str(pathlib.Path(p).resolve()),sys.argv[1:3])
    root=pathlib.Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory(prefix='jfg-capture-') as runtime:
        server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Origin)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        subprocess.run([sys.executable,str(root/'nginx'/'render.py'),'--origin',f'http://127.0.0.1:{server.server_port}','--listen',f'127.0.0.1:{port}','--runtime',runtime,'--module',module],check=True)
        args=[nginx,'-p',runtime,'-c',runtime+'/nginx.conf','-e','stderr']
        subprocess.run(args+['-t'],check=True)
        p=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL)
        try:
            for _ in range(50):
                if p.poll() is not None:raise RuntimeError('fixture proxy failed')
                try:
                    with socket.create_connection(('127.0.0.1',port),.1):break
                except OSError:time.sleep(.05)
            for mode in MODES:
                # The origin synthesizes this response only for a valid scoped PlaybackInfo POST.
                payload=json.dumps({'DeviceProfile':{'Name':mode}}).encode()
                try:
                    status,data=req(port,'/Items/'+ITEM+'/PlaybackInfo','POST',payload)
                    assert status==200 and data==body_for(mode), f'{mode}: observer mutated metadata'
                    assert mode!='truncated', 'truncated response unexpectedly complete'
                except (http.client.IncompleteRead,http.client.RemoteDisconnected):
                    assert mode=='truncated', 'unexpected short body'
                status,data=req(port,url(mode))
                if mode=='valid':assert status==200 and data.startswith(b'#EXTM3U'),mode
                else: assert status in (400,401,403,404) and not data.startswith(b'#EXTM3U'),mode
                print('PASS capture '+mode,flush=True)
                if mode=='valid':
                    base='/Videos/ActiveEncodings?PlaySessionId='+session(mode)
                    assert req(port,base+'&DeviceId=fixturedevice','DELETE')[0]==204
                    assert req(port,base+'&DeviceId=otherdevice','DELETE')[0]==403
                    assert req(port,'/Videos/ActiveEncodings?DeviceId=fixturedevice','DELETE')[0]==403
                    print('PASS exact bound cleanup only',flush=True)
        finally:
            p.send_signal(signal.SIGTERM);p.wait(timeout=5);server.shutdown();server.server_close()
if __name__=='__main__':main()
