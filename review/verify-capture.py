#!/usr/bin/env python3
"""Independent bounded PlaybackInfo observation checks using a toy loopback origin."""
import gzip
import http.client
import http.server
import json
import os
import secrets
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

TOKEN=secrets.token_hex(16)
USER=secrets.token_hex(16)
ITEM=secrets.token_hex(16)
SOURCE={'Id':ITEM,'Path':'/synthetic/movie.mp4','Type':'Default','Protocol':'File','IsRemote':False,'IsInfiniteStream':False,'RequiresOpening':False,'RequiresClosing':False,'VideoType':'VideoFile','SupportsDirectPlay':True,'SupportsDirectStream':True,'SupportsTranscoding':True}
DTO={'Id':ITEM,'MediaType':'Video','PlayAccess':'Full','MediaSources':[SOURCE]}
ME={'Id':USER,'Policy':{'IsDisabled':False,'EnableMediaPlayback':True,'EnablePlaybackRemuxing':True,'EnableAudioPlaybackTranscoding':True,'EnableVideoPlaybackTranscoding':True}}


def require(ok,label):
    if not ok: raise AssertionError(label)


def main():
    state={'mode':'valid','session':None,'hits':0}
    def media(s):return '/Videos/'+ITEM+'/master.m3u8?MediaSourceId='+ITEM+'&PlaySessionId='+s+'&SegmentContainer=mp4&ApiKey='+TOKEN
    class Origin(http.server.BaseHTTPRequestHandler):
        protocol_version='HTTP/1.1'
        def log_message(self,*args):pass
        def reply(self,b,typ='application/json',enc=None,chunk=False):
            self.send_response(200);self.send_header('Content-Type',typ)
            if enc:self.send_header('Content-Encoding',enc)
            if chunk:self.send_header('Transfer-Encoding','chunked')
            else:self.send_header('Content-Length',str(len(b)))
            self.end_headers()
            if chunk:
                # Deliberately split small pieces including a multibyte character; no media body filter.
                for i in range(0,len(b),31):
                    piece=b[i:i+31];self.wfile.write(f'{len(piece):x}\r\n'.encode()+piece+b'\r\n');self.wfile.flush()
                self.wfile.write(b'0\r\n\r\n');self.wfile.flush()
            else:self.wfile.write(b)
        def do_GET(self):
            path=self.path.split('?')[0]
            if path=='/Users/Me': self.reply(json.dumps(ME).encode());return
            if path=='/Items/'+ITEM: self.reply(json.dumps(DTO).encode());return
            if path=='/Items/'+ITEM+'/PlaybackInfo':
                mode=state['mode']; session=state['session']; src={**SOURCE,'TranscodingUrl':media(session)}
                p={'PlaySessionId':session,'MediaSources':[src],'Synthetic':'é'}
                if mode=='negative':p['ErrorCode']='NoCompatibleStream'
                elif mode=='foreign-source':src['Id']=secrets.token_hex(16)
                elif mode=='oversize':p['Padding']='x'*530000
                b=json.dumps(p,ensure_ascii=False).encode()
                if mode=='malformed':b=b[:-1]
                elif mode=='duplicate':b=b[:-1]+b',"playsessionid":"'+session.encode()+b'"}'
                if mode=='encoded':self.reply(gzip.compress(b),enc='gzip')
                else:self.reply(b,typ='text/plain' if mode=='type' else 'application/json',chunk=mode=='valid')
                return
            if path=='/Videos/'+ITEM+'/master.m3u8':
                state['hits']+=1;self.reply(b'#EXTM3U\n# synthetic bytes\n',typ='application/vnd.apple.mpegurl');return
            self.send_response(404);self.send_header('Content-Length','0');self.end_headers()
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Origin)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    root=Path(__file__).resolve().parents[1]
    try:
        with tempfile.TemporaryDirectory(prefix='jfg-independent-capture-') as name:
            work=Path(name)
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            args=['python3',str(root/'nginx'/'render.py'),'--origin',f'http://127.0.0.1:{server.server_port}','--listen',f'127.0.0.1:{port}','--runtime',str(work),'--module',os.environ['JF_NJS_MODULE']]
            subprocess.run(args,stdout=subprocess.DEVNULL,check=True)
            argv=[os.environ['JF_NGINX_BIN'],'-p',str(work)+'/','-c',str(work/'nginx.conf'),'-e','stderr']
            subprocess.run(argv+['-t'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            proc=subprocess.Popen(argv,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                for _ in range(100):
                    try:
                        with socket.create_connection(('127.0.0.1',port),timeout=.1):break
                    except OSError:time.sleep(.05)
                else:raise AssertionError('local fixture listening')
                def request(path,headers=None):
                    conn=http.client.HTTPConnection('127.0.0.1',port,timeout=10)
                    try:
                        conn.request('GET',path,headers=headers or {});r=conn.getresponse();return r.status,r.read(1<<20)
                    finally:conn.close()
                for mode in ('valid','negative','foreign-source','oversize','malformed','duplicate','encoded','type'):
                    state['mode']=mode;state['session']=secrets.token_hex(16)
                    s,b=request('/Items/'+ITEM+'/PlaybackInfo',{'Authorization':'MediaBrowser Token="'+TOKEN+'"'})
                    require(s==200 and b,'original negotiation response returned for fixture '+mode)
                    previous=state['hits']
                    s,b=request(media(state['session']))
                    if mode=='valid':
                        require(s==200 and b.startswith(b'#EXTM3U') and state['hits']==previous+1,'valid chunked response yields usable bound job')
                    else:
                        require(s in (400,401,403,404) and state['hits']==previous,'no job created from '+mode+' negotiation')
                    print('PASS PlaybackInfo capture '+mode+': '+('issued bound job admitted' if mode=='valid' else 'no media forward'))
            finally: proc.terminate();proc.wait(timeout=10)
    finally:server.shutdown();server.server_close();thread.join(timeout=3)

if __name__=='__main__':
    try:main()
    except Exception as e:
        print('FAIL '+(str(e) if isinstance(e,AssertionError) else type(e).__name__))
        raise SystemExit(1) from None
