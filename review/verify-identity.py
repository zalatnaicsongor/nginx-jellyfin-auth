#!/usr/bin/env python3
"""Independent regression against the disposable fixture, never a deployed host."""
import json
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests' / 'integration'))
from support import auth, load, loopback, request, require, run_safely


def main():
    root, fixture = load()
    gateway = os.environ['JF_GATEWAY']
    loopback(gateway)
    require(gateway != fixture['origin'], 'separate gateway listener')
    account = fixture['accounts']['viewer']
    rival = fixture['accounts']['restricted']
    # The gateway must forward the same token it checked despite optional syntactic whitespace.
    source = auth(account)['Authorization']
    before = source.replace(', ', '  , ') + ' '
    status, _, data, *_ = request(gateway, '/Users/Me', {'Authorization':before})
    require(status == 200 and json.loads(data)['Id'] == account['id'], 'one canonical forwarded user identity')
    print('PASS canonical header maps to the checked user identity')
    # A valid token from another account is not an alias or fallback identity.
    status, _, _, *_ = request(gateway, '/Users/Me?ApiKey='+rival['token'], auth(account))
    require(status in (400,401,403), 'conflicting explicit principals rejected')
    print('PASS conflicting principals rejected')
    # Normal report/ping are simply authenticated API calls in this profile.
    item=fixture['items']['public']['id']
    status, _, info, *_ = request(gateway, '/Items/'+item+'/PlaybackInfo',auth(account))
    require(status==200,'ordinary authenticated playback negotiation')
    session=json.loads(info)['PlaySessionId']
    payload=json.dumps({'ItemId':item,'MediaSourceId':item,'PlaySessionId':session,'PlayMethod':'DirectPlay'}).encode()
    status, _, _, *_=request(gateway,'/Sessions/Playing',{**auth(account),'Content-Type':'application/json'},'POST',payload)
    require(status==204,'authorized playback report')
    status, _, _, *_=request(gateway,'/Sessions/Playing',{'Content-Type':'application/json'},'POST',payload)
    require(status in (400,401,403,404),'anonymous report denied')
    status, _, _, *_=request(gateway,'/Sessions/Playing/Ping?PlaySessionId='+session,auth(account),'POST')
    require(status==204,'authorized playback ping')
    status, _, _, *_=request(gateway,'/Sessions/Playing/Ping?PlaySessionId='+session,method='POST')
    require(status in (400,401,403,404),'anonymous ping denied')
    print('PASS ordinary authenticated playback reports and ping; anonymous denied')
    # Identity-safe protected image cookies: ensure the opaque secret isn't written to proxy logs.
    headers = {**auth(account), 'Sec-Fetch-Site':'same-origin', 'Sec-Fetch-Mode':'cors'}
    status, h, _, *_ = request(gateway, '/Users/Me', headers)
    cookies = [c for c in h.getall('set-cookie') if c.startswith('__Host-jfgw=')]
    require(status==200 and len(cookies)==1, 'private opaque session cookie issued')
    opaque = cookies[0].split(';',1)[0].split('=',1)[1]
    require(len(opaque)==48 and opaque != account['token'], 'cookie is independent of underlying bearer')
    path='/Items/'+fixture['items']['public']['id']+'/Images/Primary'
    status, _, _, *_ = request(gateway,path,{'Cookie':'__Host-jfgw='+opaque, 'Sec-Fetch-Site':'same-origin','Sec-Fetch-Mode':'no-cors'})
    require(status==200,'valid same-origin opaque session reads authorized asset')
    # Retrieve another allowed resource with its own separate browser session; body-level
    # library policy is delegated to Jellyfin in this profile, not a local cookie ACL.
    status,h,_,*_=request(gateway,'/Users/Me',{**auth(rival), 'Sec-Fetch-Site':'same-origin','Sec-Fetch-Mode':'cors'})
    cookies=[c for c in h.getall('set-cookie') if c.startswith('__Host-jfgw=')]
    require(status==200 and len(cookies)==1,'separate cookie for second user')
    restricted=cookies[0].split(';',1)[0].split('=',1)[1]
    require(restricted!=opaque and restricted!=rival['token'],'independent opaque values')
    status,_,_,*_=request(gateway,path,{'Cookie':'__Host-jfgw='+restricted,'Sec-Fetch-Site':'same-origin','Sec-Fetch-Mode':'no-cors'})
    require(status==200,'second valid browser user reads allowed artwork')
    print('PASS separate opaque browser sessions for real user credentials')
    runtime=Path(os.environ['JF_GATEWAY_NGINX_PID_FILE']).parent
    logs=[p for p in runtime.rglob('*') if p.is_file() and (p.suffix=='.log' or p.name=='stderr')]
    secrets=(opaque,restricted,account['token'],rival['token'])
    require(logs and not any(s.encode() in p.read_bytes() for p in logs for s in secrets),'no bearer or cookie in gateway log sinks')
    print('PASS gateway log sinks exclude fixture bearer and opaque cookie values')


if __name__=='__main__':
    run_safely(main)
