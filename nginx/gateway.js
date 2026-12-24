/* NGINX+njs access controller. Policy checks live in policy.js. */
import settings from './settings.js';
import policy from './policy.js';
import {rawHeader,parsePath,query,credential,jsonUnique,cookie,uuid} from './request.js';
import crypto from 'crypto';

const DIGEST = value => crypto.createHash('sha256').update(value).digest('hex');
const isJSON = value => typeof value==='string' && /^application\/json(?:\s*;\s*charset\s*=\s*utf-8)?$/i.test(value);
const plain = value => !value || value.toLowerCase()==='identity';
const deny = (r,status) => {r.return(status);};
const own = (o,k) => Object.prototype.hasOwnProperty.call(o,k);

function sameOrigin(r) {
    // Headers alone aren't authentication; this only gates use of an already
    // validated opaque browser session, and avoids ambient cross-origin use.
    try {
        if(rawHeader(r,'Sec-Fetch-Site')!=='same-origin') return false;
        const origin=rawHeader(r,'Origin');
        if(origin!==null && origin!==settings.publicOrigin) return false;
        const mode=rawHeader(r,'Sec-Fetch-Mode');
        return ['cors','same-origin','no-cors','navigate'].includes(mode);
    } catch { return false; }
}
function entry(r) {
    if(r.variables.host!==settings.host || (r.variables.jfg_peer_ok||'0')!=='1') return false;
    if(settings.trustedProxy) {
        const ip=rawHeader(r,'CF-Connecting-IP');
        // Missing/malformed trusted-edge client address may not become LAN identity.
        if(!ip||ip!==r.variables.remote_addr||ip===r.variables.realip_remote_addr)return false;
    }
    const h=rawHeader(r,'host');
    return h===settings.authority || (settings.publicOrigin.startsWith('https://') && h===settings.host+':443');
}
function cookieState(id) {
    if(!id)return null;
    const raw=ngx.shared.browser.get(DIGEST(id));
    if(typeof raw!=='string')return null;
    const v=JSON.parse(raw);
    if(!v || typeof v.token!=='string' || uuid(v.id)!==v.id || DIGEST(v.token)!==v.digest) return null;
    return v;
}
async function metadata(r,path,token) {
    // Caller constructs only fixed internal resource paths from validated UUIDs.
    let response;
    try {
        response=await ngx.fetch(settings.origin+path, {method:'GET', verify:true,
            max_response_body_size:settings.metadataCap, headers:{
                Authorization:'MediaBrowser Token="'+token+'"',
                Host:settings.authority,
                'X-Forwarded-For':r.variables.remote_addr,
                'X-Forwarded-Proto':settings.externalScheme,
                'X-Forwarded-Host':settings.authority,
                'X-Forwarded-Port':String(settings.externalPort),
                Accept:'application/json','Accept-Encoding':'identity'
            }});
    } catch {return {failure:true};}
    if(response.status===401||response.status===403||response.status===404)return {denied:true};
    if(response.status!==200 || !isJSON(response.headers.get('Content-Type')) || !plain(response.headers.get('Content-Encoding')))return {failure:true};
    try {
        const data=jsonUnique(await response.text(),settings.metadataCap);
        if(!data || Array.isArray(data) || typeof data!=='object')return {failure:true};
        return {data};
    } catch {return {failure:true};}
}
function jobRecord(session) {
    if(!session)return null;
    const x=ngx.shared.jobs.get(session);
    return typeof x==='string'?JSON.parse(x):null;
}
function setCandidate(r, identity, token, oldId, oldState) {
    if(!settings.cookies || !sameOrigin(r) || (r.method!=='GET'&&r.method!=='HEAD'))return;
    if(oldId&&oldState&&oldState.id===identity.id&&oldState.digest===identity.digest)return;
    // Private per-request JS variable: never logged, persisted or forwarded.
    r.variables.jfg_cookie_candidate=JSON.stringify({id:identity.id,digest:identity.digest,token});
}
async function access(r) {
    // These are also initialized in the renderer; no trust in supplied headers.
    try {
        if(!entry(r))return deny(r,403);
        if(rawHeader(r,'X-HTTP-Method-Override')!==null || rawHeader(r,'X-Method-Override')!==null ||
           rawHeader(r,'X-HTTP-Method')!==null)return deny(r,400);
        const path=parsePath(r.variables.request_uri,r.uri);
        const args=query(r.variables.request_uri);
        const route=policy.classify(r.method,path,args);
        if(!route)return deny(r,403);
        const creds=credential(r,args);
        r.variables.jfg_auth=creds.canonical||'';
        const oldId=settings.cookies?cookie(r):null;
        const oldState=oldId?cookieState(oldId):null;
        if(route.kind==='public') {
            // Public methods are explicit, not arbitrary pre-authenticated APIs.
            if(route.action==='login' && sameOrigin(r) && oldId)r.variables.jfg_cookie_delete=oldId;
            return; // narrowly reviewed bootstrap operations only
        }
        let token=creds.token;
        const cookieOnly=!token;
        if(cookieOnly) {
            if(!settings.cookies || !route.cookie ||
               (r.method!=='GET'&&r.method!=='HEAD') || !sameOrigin(r) || !oldState) return deny(r,401);
            token=oldState.token;
            r.variables.jfg_auth='MediaBrowser Token="'+token+'"';
        }
        if(!token)return deny(r,401);
        const digest=DIGEST(token);
        if(!cookieOnly&&oldState&&oldState.digest!==digest) {
            // Ambient stale *valid* alternate identity is not a second authority.
            // A successful explicit password-login or logout clears the old session.
            return deny(r,403);
        }
        // njs 1.0.3's deferred access body-reader is scheduled at the first
        // access invocation. Start a required bounded read before any metadata
        // fetch/async continuation, otherwise it may never be scheduled.
        let requestBody=null;
        if(route.kind==='playback'&&r.method==='POST'||route.kind==='report') {
            if(route.phase==='ping'||route.phase==='cleanup') {
                const reportBody=await r.readRequestText();
                if(reportBody&&reportBody.length!==0)return deny(r,400);
            } else {
                if(!isJSON(rawHeader(r,'Content-Type'))||!plain(rawHeader(r,'Content-Encoding')))return deny(r,400);
                requestBody=jsonUnique(await r.readRequestText(),settings.metadataCap);
            }
        }
        const identityResult=await metadata(r,'/Users/Me',token);
        if(!identityResult.data)return deny(r,identityResult.failure?503:401);
        const me=identityResult.data;
        const userId=uuid(me.Id);
        if(!userId || !me.Policy || me.Policy.IsDisabled!==false)return deny(r,401);
        if(cookieOnly&&(oldState.id!==userId || oldState.digest!==digest))return deny(r,401);
        const identity={id:userId,digest,me};
        if(route.ownUser && route.ownUser!==userId)return deny(r,403);
        if(own(args,'userid') && uuid(args.userid)!==userId)return deny(r,403);
        if(route.kind==='media'||route.kind==='playback') {
            if(!route.id || uuid(route.id)!==route.id)return deny(r,403);
            // Item lookup validates exact user's visibility; scoped source metadata is
            // needed for local playback and sidecar selection. No fresh PlaySessionId is used.
            const itemResult=await metadata(r,'/Items/'+route.id+'?Fields=MediaSources,MediaStreams',token);
            if(!itemResult.data)return deny(r,itemResult.failure?503:403);
            if(route.kind==='playback') {
                if(!policy.allowPlaybackRequest(route,itemResult.data,identity,requestBody))return deny(r,403);
                r.variables.jfg_capture=JSON.stringify({item:route.id,id:userId,digest});
            } else {
                const session=jobRecord(route.session);
                if(!policy.allowItem(route,itemResult.data,identity,null,session))return deny(r,403);
            }
        } else if(route.kind==='report') {
            let resource,binding;
            if(route.phase==='ping'||route.phase==='cleanup') {
                binding=jobRecord(route.session);
                resource=policy.reportResource(route,null,binding);
            } else {
                resource=policy.reportResource(route,requestBody);
                binding=resource?jobRecord(resource.session):null;
            }
            if(!resource||uuid(resource.id)!==resource.id)return deny(r,403);
            const itemResult=await metadata(r,'/Items/'+resource.id+'?Fields=MediaSources,MediaStreams',token);
            if(!itemResult.data)return deny(r,itemResult.failure?503:403);
            if(!policy.allowReport(resource,itemResult.data,identity,binding))return deny(r,403);
        } else if(route.kind!=='api')return deny(r,403);
        if(route.action==='logout' && sameOrigin(r) && oldId)r.variables.jfg_cookie_delete=oldId;
        if(!cookieOnly && route.action!=='logout')setCandidate(r,identity,token,oldId,oldState);
        // All private checks passed; implicit allow in JS access phase is intentional here.
    } catch {
        // Never log raw request data. Any exception in the access path denies.
        return deny(r,403);
    }
}
function addCookie(r,value) {
    let v=r.headersOut['Set-Cookie'];
    if(v===undefined)v=[];
    if(!Array.isArray(v))v=[v];
    r.headersOut['Set-Cookie']=[...v,value];
}
function headers(r) {
    if(r.status<200||r.status>=300)return;
    try {
        const old=r.variables.jfg_cookie_delete;
        if(old) {
            ngx.shared.browser.delete(DIGEST(old));
            addCookie(r,'__Host-jfgw=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0');
        }
        const candidate=r.variables.jfg_cookie_candidate;
        if(candidate) {
            // Add only after successful access + successful upstream response.
            const id=Buffer.from(globalThis.crypto.getRandomValues(new Uint8Array(24))).toString('hex');
            if(ngx.shared.browser.add(DIGEST(id),candidate,settings.cookieTTL*1000))
                addCookie(r,'__Host-jfgw='+id+'; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age='+settings.cookieTTL);
        }
    } catch {
        // If state cannot be stored, no new browser authorization is issued.
    }
}
function playbackHeaders(r) {
    headers(r);
    const length=r.headersOut['Content-Length'];
    // Capture only when upstream has actually produced ordinary, bounded JSON.
    if(r.status!==200||!r.variables.jfg_capture||
       !isJSON(r.headersOut['Content-Type'])||!plain(r.headersOut['Content-Encoding'])||
       (length!==undefined&&(!/^\d+$/.test(String(length))||Number(length)>settings.metadataCap)))
        r.variables.jfg_capture='';
    else r.variables.jfg_capture_length=length===undefined?'':String(length);
}
function playbackBody(r,data,flags) {
    // Important: this filter is attached only to PlaybackInfo metadata.
    // Forward exact original bytes regardless of the observation outcome.
    try {
        if(r.variables.jfg_capture) {
            const previous=r.rawVariables.jfg_capture_bytes||Buffer.alloc(0);
            const size=previous.length+data.length;
            // Each rawVariables update can allocate request-pool memory. Bound
            // both aggregate bytes AND cumulative concat/copy work/fragment count.
            const work=Number(r.variables.jfg_capture_work||'0')+size;
            const chunks=Number(r.variables.jfg_capture_chunks||'0')+1;
            if(size>settings.metadataCap || work>settings.captureWorkCap || chunks>settings.captureChunkCap) {
                r.variables.jfg_capture=''; r.rawVariables.jfg_capture_bytes=Buffer.alloc(0);
            } else {
                r.variables.jfg_capture_work=String(work);
                r.variables.jfg_capture_chunks=String(chunks);
                const bytes=Buffer.concat([previous,data]);
                if(flags.last) {
                    const expectedLength=r.variables.jfg_capture_length;
                    if(expectedLength!=='' && Number(expectedLength)!==bytes.length)throw Error('capture-incomplete');
                    const context=JSON.parse(r.variables.jfg_capture);
                    const body=jsonUnique(bytes.toString('utf8'),settings.metadataCap);
                    const record=policy.bindPlayback(body,{id:context.id,digest:context.digest},context.item);
                    if(record&&uuid(record.session)===record.session&&record.id===context.item&&
                        record.owner===context.id&&record.digest===context.digest) {
                        // Never reassign existing session ID or renew its TTL by observation.
                        const serialized=JSON.stringify(record);
                        if(serialized.length<=32768)ngx.shared.jobs.add(record.session,serialized,settings.jobTTL*1000);
                    }
                    r.variables.jfg_capture='';r.rawVariables.jfg_capture_bytes=Buffer.alloc(0);
                } else r.rawVariables.jfg_capture_bytes=bytes;
            }
        }
    } catch {
        r.variables.jfg_capture='';r.rawVariables.jfg_capture_bytes=Buffer.alloc(0);
    }
    r.sendBuffer(data,flags);
}
const assets=new Set(settings.assets);
function staticAccess(r) {
    try {
        if(!entry(r)||!['GET','HEAD'].includes(r.method))return deny(r,403);
        let raw=r.variables.request_uri.split('?')[0];const path=decodeURIComponent(raw);
        if(path!==r.uri||raw.length>4096||path.includes('\\')||path.includes('//')||
           /[\u0000-\u001f\u007f]/.test(path)||path.split('/').some(s=>s==='.'||s==='..')||
           /%2f|%5c|%25/i.test(raw)||!assets.has(path))return deny(r,404);
        // Only local, version-reviewed package files; no upstream fallback here.
    } catch {return deny(r,404);}
}

export default {access,headers,playbackHeaders,playbackBody,staticAccess};
