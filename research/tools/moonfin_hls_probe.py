"""Observe Moonfin 3.2.0 packaged HLS bridge on loopback; not an auth test.
Prepare files as in research/moonfin.md. No production host arguments accepted.
Only same-origin loopback subresources are allowed and credentials are synthetic.
"""
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from threading import Thread
from playwright.sync_api import sync_playwright
import argparse, shutil
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('fixture_root',type=Path)
parser.add_argument('--chromium',default=shutil.which('chromium'))
args=parser.parse_args()
root=args.fixture_root.resolve(strict=True)
rows=[]
class Local(SimpleHTTPRequestHandler):
 def log_message(self,*a): pass
 def do_GET(self):
  u=urlsplit(self.path)
  if u.path.startswith('/fx/'):
   parts=u.path.split('/')
   if len(parts)!=4 or parts[2] not in {'explicit','plain'} or parts[3] not in {'master.m3u8','v.m3u8','init.mp4','s0.m4s','s1.m4s','s2.m4s','s3.m4s'}:
    self.send_error(404);return
   _,_,mode,name=parts
   q='ApiKey' in parse_qs(u.query); h='Authorization' in self.headers or 'X-Emby-Token' in self.headers
   rows.append((mode,name,q,h))
   if name=='master.m3u8': data='#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=200000,CODECS="avc1.64000a"\nv.m3u8\n'
   elif name=='v.m3u8': data=(root/'fixture'/name).read_text()
   else: data=(root/'fixture'/name).read_bytes()
   if isinstance(data,str):
    if mode=='explicit': data=data.replace('v.m3u8','v.m3u8?ApiKey=synthetic-marker').replace('init.mp4','init.mp4?ApiKey=synthetic-marker').replace('.m4s','.m4s?ApiKey=synthetic-marker')
    data=data.encode()
   self.send_response(200);self.send_header('Content-type','application/vnd.apple.mpegurl' if name.endswith('.m3u8') else 'video/mp4');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data);return
  return super().do_GET()
srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Local,directory=str(root/'public')))
Thread(target=srv.serve_forever,daemon=True).start(); base=f'http://127.0.0.1:{srv.server_port}'
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=args.chromium,args=['--disable-dev-shm-usage','--autoplay-policy=no-user-gesture-required','--no-sandbox','--enable-unsafe-swiftshader'])
 print('chromium',b.version)
 for mode in ('plain','explicit'):
  ctx=b.new_context(service_workers='block'); pg=ctx.new_page()
  pg.route('**/*',lambda route: route.continue_() if urlsplit(route.request.url).netloc==f'127.0.0.1:{srv.server_port}' else route.abort())
  pg.goto(base+'/Moonfin/Web/',wait_until='domcontentloaded',timeout=30000)
  pg.wait_for_function('window.MoonfinHlsBridge && window.Hls && window.Hls.isSupported()',timeout=20000)
  # Use actual upstream bridge + shipped hls.js from unmodified release on
  # an isolated synthetic URL; no auth on this local fixture.
  res=pg.evaluate('''async ([url])=>{let v=document.createElement("video");v.muted=true;document.body.append(v);let fatal=null;const h=MoonfinHlsBridge.attach(v,url,true,(t,d,s)=>{fatal=[t,d,s]});if(!h)return {attached:false};try{await Promise.race([v.play(),new Promise((_,r)=>setTimeout(()=>r("timeout"),8000))])}catch(e){}const start=Date.now();while(!fatal && v.currentTime<.25 && Date.now()-start<5500)await new Promise(r=>setTimeout(r,100));const result={attached:true,time:v.currentTime,readyState:v.readyState,fatal};h.destroy();return result}''',[base+f'/fx/{mode}/master.m3u8?ApiKey=synthetic-marker'])
  print(mode,res, sorted(set(t[1:] for t in rows if t[0]==mode)))
  assert res['time']>0 and not res['fatal']; classes={n:(q,h) for m,n,q,h in rows if m==mode}; assert classes['master.m3u8']==(True,False) and classes['init.mp4']==(mode=='explicit',False) and classes['s0.m4s']==(mode=='explicit',False)
  ctx.close()
 b.close()
srv.shutdown()
