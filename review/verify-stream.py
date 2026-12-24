#!/usr/bin/env python3
"""Positive synthetic transport crosscheck. Only local fixtures; never prints URLs or headers."""
import json, os, re, subprocess, sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tests"/"integration"))
from support import auth, load, loopback, request, require, run_safely

def main():
    _,f=load()
    gate=os.environ['JF_GATEWAY'];g=loopback(gate)
    require(f['origin']!=gate,"gateway listener required")
    item=f['items']['public']['id'];account=f['accounts']['viewer']
    def resolve(base,uri):
        u=urlsplit(urljoin(gate+base,uri))
        require((u.scheme,u.netloc)==(g.scheme,g.netloc) and not u.fragment,"same-origin fixture child required")
        return u.path+('?'+u.query if u.query else '')
    def read(base,path):
        s,h,b,*_=request(base,path,max_bytes=16<<20,timeout=60)
        require(s==200 and b,"expected successful fixture GET")
        return b
    def probe(payload):
        proc=subprocess.run(['ffprobe','-v','error','-select_streams','v:0','-count_frames','-show_entries',
                             'stream=codec_name,width,height,nb_read_frames','-of','json','-i','pipe:0'],
                            input=payload,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20)
        require(proc.returncode==0 and not proc.stderr,"valid decodable silent fixture video")
        v=json.loads(proc.stdout)['streams'][0]
        require((v['codec_name'],v['width'],v['height'])==('h264',320,180),"fixture codec and geometry")
        n=int(v['nb_read_frames']);require(n>1,"multiple decodable frames");return n
    if os.environ.get('JF_FIXTURE_SUBTITLE')=='1':
        s,_,d,*_=request(gate,'/Items/'+item+'/PlaybackInfo',auth(account))
        require(s==200,'subtitle source metadata')
        src=json.loads(d)['MediaSources'][0]
        subs=[st for st in src['MediaStreams'] if st['Type']=='Subtitle' and st.get('IsExternal')]
        require(len(subs)==1,'fixture external subtitle indexed exactly once');idx=subs[0]['Index']
        for suffix in ('Stream.srt','0/Stream.vtt'):
            subpath=f'/Videos/{item}/{src["Id"]}/Subtitles/{idx}/{suffix}'
            result=[]
            for base in (f['origin'],gate):
                s,h,d,*_=request(base,subpath,auth(account))
                require(s==200 and b'Synthetic cue one' in d,'read expected subtitle cue')
                result.append(d)
            require(result[0]==result[1],'subtitle byte-for-byte origin parity')
        print('PASS declared external subtitle: indexed SRT and VTT with explicit start, cue and bytes equal local origin',flush=True)
    for container in ('ts','mp4'):
        profile={'Name':'Review','MaxStreamingBitrate':5000000,'DirectPlayProfiles':[],
                 'TranscodingProfiles':[{'Container':container,'Type':'Video','VideoCodec':'h264','AudioCodec':'aac',
                  'Protocol':'hls','Context':'Streaming','MinSegments':1,'SegmentLength':3}],
                 'CodecProfiles':[],'ContainerProfiles':[],'SubtitleProfiles':[]}
        body={'EnableDirectPlay':False,'EnableDirectStream':False,'EnableTranscoding':True,'DeviceProfile':profile}
        s,_,r,*_=request(gate,'/Items/'+item+'/PlaybackInfo',{**auth(account),'Content-Type':'application/json'},
                         'POST',json.dumps(body).encode(),timeout=60)
        require(s==200,"authenticated playback metadata")
        m=resolve('/',next(x['TranscodingUrl'] for x in json.loads(r)['MediaSources'] if x.get('TranscodingUrl')))
        master=read(gate,m).decode()
        media=lambda t:[x.strip() for x in t.splitlines() if x.strip() and not x.startswith('#')]
        v=resolve(m,media(master)[0]);manifest=read(gate,v).decode()
        require(master.startswith('#EXTM3U') and manifest.startswith('#EXTM3U'),"nested HLS playlists")
        segs=[resolve(v,seg) for seg in media(manifest)]
        require(len(segs)>=3 and len(set(segs))==len(segs),"multiple distinct segments for seek")
        init_uri=re.findall(r'^#EXT-X-MAP:.*?URI="([^"]+)"',manifest,re.M)
        require(len(init_uri)==(1 if container=='mp4' else 0),"expected container initialization")
        def compare(p):
            x=read(gate,p);y=read(f['origin'],p)
            require(x==y,'byte-for-byte same issued rendition as origin');return x
        init=compare(resolve(v,init_uri[0])) if init_uri else b''
        first=compare(segs[0]);second=compare(segs[1]);last=compare(segs[-1])
        a=probe(init+first);b=probe(init+second);c=probe(init+first+second);d=probe(init+last)
        require(c==a+b,"continuous decode across two consecutive segments")
        require(compare(segs[0])==first,"reconnected replay byte equality")
        print(f'PASS {container}: {len(segs)} listed segments, sequential {a}+{b}={c} frames, seek to final {d} frames; init and sampled payloads equal origin; replay equal',flush=True)

if __name__=='__main__':run_safely(main)
