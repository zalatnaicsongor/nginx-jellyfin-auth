/* Identity-only NGINX+njs gateway: one current-user verification per private request. */
import settings from './settings.js';
import {publicRoute,cookieArtwork} from './routes.js';
import {rawHeader,parsePath,query,credential,jsonUnique,cookie,uuid} from './request.js';
import crypto from 'crypto';

const DIGEST = value => crypto.createHash('sha256').update(value).digest('hex');
const isJSON = value => typeof value==='string' && /^application\/json(?:\s*;\s*charset\s*=\s*utf-8)?$/i.test(value);
const plain = value => !value || value.toLowerCase()==='identity';
const deny = (r,status) => {r.return(status);};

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
async function currentUser(r,token) {
    // Fixed trusted endpoint, never a caller-selected URL or resource.
    let response;
    try {
        response=await ngx.fetch(settings.origin+'/Users/Me', {method:'GET', verify:true,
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
    if(response.status===400||response.status===401||response.status===403||response.status===404)return {denied:true};
    if(response.status!==200 || !isJSON(response.headers.get('Content-Type')) || !plain(response.headers.get('Content-Encoding')))return {failure:true};
    try {
        const data=jsonUnique(await response.text(),settings.metadataCap);
        if(!data || Array.isArray(data) || typeof data!=='object')return {failure:true};
        return {data};
    } catch {return {failure:true};}
}
function setCandidate(r, identity, token, oldId, oldState) {
    if(!settings.cookies || !sameOrigin(r) || (r.method!=='GET'&&r.method!=='HEAD'))return;
    if(oldId&&oldState&&oldState.id===identity.id&&oldState.digest===identity.digest)return;
    // Private per-request JS variable: never logged, persisted or forwarded.
    r.variables.jfg_cookie_candidate=JSON.stringify({id:identity.id,digest:identity.digest,token});
}
async function access(r) {
    try {
        if(!entry(r))return deny(r,403);
        if(rawHeader(r,'X-HTTP-Method-Override')!==null || rawHeader(r,'X-Method-Override')!==null ||
           rawHeader(r,'X-HTTP-Method')!==null)return deny(r,400);
        const target=r.variables.request_uri;
        if(!target||target.length>32768||!target.startsWith('/'))return deny(r,400);
        // Only exact canonical paths may be anonymous public exceptions or cookie
        // artwork reads. Unusual *explicitly authenticated* API paths remain
        // upstream's responsibility, not an independently maintained route table.
        let path=null;
        try {path=parsePath(target,r.uri);} catch {}
        const args=query(target);
        const publicKind=publicRoute(r.method,path,args);
        const creds=credential(r,args,!!publicKind);
        r.variables.jfg_auth=creds.canonical||'';
        // Never forward the browser's opaque cookie and never prefer it over an
        // explicit bearer. Malformed/duplicate cookies cannot be used for fallback.
        let oldId=null,oldState=null;
        if(settings.cookies)try {oldId=cookie(r);oldState=cookieState(oldId);} catch {}
        if(publicKind) {
            if(creds.stripQuery) {
                // Precise audited bootstrap only: remove the literal placeholder
                // credential while retaining any legitimate sizing fields.
                const slice=target.indexOf('?');
                r.variables.args=target.slice(slice+1).split('&').filter(pair=>pair.split('=')[0].toLowerCase()!=='apikey').join('&');
            }
            if(publicKind==='login'&&sameOrigin(r)&&oldId)r.variables.jfg_cookie_delete=oldId;
            return;
        }
        let token=creds.token;
        const cookieOnly=!token;
        if(cookieOnly) {
            if(!settings.cookies||!cookieArtwork(r.method,path,args)||!sameOrigin(r)||!oldState)return deny(r,401);
            token=oldState.token;
            r.variables.jfg_auth='MediaBrowser Token="'+token+'"';
        }
        if(!token)return deny(r,401);
        const digest=DIGEST(token);
        // /Users/Me, not presence of ApiKey or a mere 2xx, establishes a current
        // user (not a server API key). Fresh for every protected request.
        const result=await currentUser(r,token);
        if(!result.data)return deny(r,result.failure?503:401);
        const me=result.data,userId=uuid(me.Id);
        if(!userId||!me.Policy||me.Policy.IsDisabled!==false)return deny(r,401);
        if(cookieOnly&&(oldState.id!==userId||oldState.digest!==digest))return deny(r,401);
        const logout=r.method==='POST'&&path&&path.toLowerCase()==='/sessions/logout';
        if(logout&&sameOrigin(r)&&oldId)r.variables.jfg_cookie_delete=oldId;
        if(!cookieOnly&&!logout) {
            // A successful explicit identity supersedes a stale browser cookie;
            // it is independently verified and is the only forwarded authority.
            if(oldState&&oldState.digest!==digest&&sameOrigin(r))r.variables.jfg_cookie_delete=oldId;
            setCandidate(r,{id:userId,digest},token,oldId,oldState);
        }
        // All ordinary authenticated API/action/resource decisions remain Jellyfin's.
        // No item lookup, source/session binding, PlaybackInfo processing or cache.
    } catch {return deny(r,403);}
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
function staticAccess(r) {
    try {
        if(!entry(r)||!['GET','HEAD'].includes(r.method))return deny(r,403);
        let raw=r.variables.request_uri.split('?')[0];const path=decodeURIComponent(raw);
        if(path!==r.uri||raw.length>4096||path.includes('\\')||path.includes('//')||
           /[\u0000-\u001f\u007f]/.test(path)||path.split('/').some(s=>s==='.'||s==='..')||
           /%2f|%5c|%25/i.test(raw))return deny(r,404);
        // This handler is installed ONLY on exact release-manifest file locations.
    } catch {return deny(r,404);}
}

export default {access,headers,staticAccess};
