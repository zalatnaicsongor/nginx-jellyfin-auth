/* Canonical credential interpretation for Jellyfin 12.4 identity-only ingress. No IO. */
const tokenRe = /^[a-fA-F0-9]{32}$/;
const idRe = /^(?:[a-fA-F0-9]{32}|[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12})$/;
export function uuid(s) { const id=typeof s==='string'&&idRe.test(s)?s.replace(/-/g,'').toLowerCase():null; return id==='00000000000000000000000000000000'?null:id; }
export function rawHeader(r, name) {
    const v = r.rawHeadersIn.filter(x => x[0].toLowerCase() === name.toLowerCase());
    if(v.length > 1) throw Error('duplicate-header');
    return v.length ? v[0][1] : null;
}
export function parsePath(uri, normalized) {
    const path = uri.split('?')[0];
    if(path.length>2048 || path !== normalized || !/^\/[a-zA-Z0-9._~+@/-]*$/.test(path) || path.includes('//') || path.split('/').some(s=>s==='.'||s==='..')) throw Error('path');
    return path;
}
// Parse the full query only to identify credential carriers and audited exceptions.
// Leave unrelated repeated parameters untouched on authenticated API forwarding.
export function query(uri) {
    const cut=uri.indexOf('?'); const out=Object.create(null);
    if(cut===-1) return out;
    const q=uri.slice(cut+1);
    if(q.length>32768) throw Error('query-size');
    if(!q) return out;
    const parts=q.split('&');
    if(parts.length>128) throw Error('query-count');
    for(const part of parts) {
        if(!part)continue;
        const i=part.indexOf('='), raw=i<0?part:part.slice(0,i);
        const k=decodeURIComponent(raw.replace(/\+/g,' ')).toLowerCase();
        if(!k || /[\u0000-\u001f\u007f]/.test(k))throw Error('query-key');
        const v=decodeURIComponent(i<0?'':part.slice(i+1).replace(/\+/g,' '));
        if(/[\u0000-\u001f\u007f]/.test(v))throw Error('query-control');
        if(k==='apikey'||k==='api_key') {
            if(raw.toLowerCase()!==k || k in out || i<0)throw Error('query-credential-ambiguous');
        }
        if(k in out)out[k]=Array.isArray(out[k])?[...out[k],v]:[out[k],v];else out[k]=v;
    }
    return out;
}
const placeholder=s=>s===''||s==='null'||s==='undefined';
export function parseAuth(header,publicBootstrap=false) {
    if(header===null) return {token:null,canonical:null};
    if(header.length>8192) throw Error('auth-size');
    const prefix=/^MediaBrowser /i.exec(header);
    if(!prefix) throw Error('auth-scheme');
    const seen=Object.create(null);
    let i=prefix[0].length;
    while(i<header.length) {
        const m=/^\s*(Client|Device|DeviceId|Version|Token)="([^"\\\r\n\u0000-\u001f\u007f]*)"\s*(,|$)/.exec(header.slice(i));
        if(!m || m[1] in seen) throw Error('auth-ambiguous');
        seen[m[1]]=m[2];i+=m[0].length;
        if(m[3] && i===header.length) throw Error('auth-trailing');
    }
    if(!Object.keys(seen).length) throw Error('auth-empty');
    // Jellyfin URL-decodes parameter values. Only literal opaque 32-hex user tokens are supported.
    if('Token' in seen && !tokenRe.test(seen.Token)) {
        if(!publicBootstrap||!placeholder(seen.Token))throw Error('auth-token');
        delete seen.Token; // observed Stock Web placeholder is not a real credential
    }
    const keys=Object.keys(seen);
    return {token:seen.Token||null,canonical:keys.length?'MediaBrowser '+keys.map(k=>k+'="'+seen[k]+'"').join(', '):null};
}
export function credential(r,args,publicBootstrap=false) {
    const original=rawHeader(r,'authorization');
    const parsed=parseAuth(original,publicBootstrap);
    const ht=parsed.token;
    let qt=args.apikey;
    let stripQuery=false;
    if(qt!==undefined&&!tokenRe.test(qt)) {
        if(!publicBootstrap||!placeholder(qt))throw Error('query-token');
        stripQuery=true;qt=undefined;
    }
    if('api_key' in args) throw Error('legacy-query');
    if(ht && qt && ht!==qt) throw Error('conflicting-token');
    const token=ht||qt||null;
    // Pinned strict profile: no legacy credential can independently authenticate.
    // Redundant identical legacy X-Emby-Token headers from clients are stripped upstream.
    for(const n of ['x-emby-token','x-mediabrowser-token']) {
        const v=rawHeader(r,n);
        if(v!==null && (!token || v!==token) && !(publicBootstrap&&placeholder(v))) throw Error('legacy-conflict');
    }
    if(rawHeader(r,'x-emby-authorization')!==null) throw Error('legacy-auth');
    // Always place the checked explicit bearer in Jellyfin's highest-precedence
    // canonical Authorization field, even when originally supplied by query.
    const canonical=token&&!ht?(parsed.canonical?parsed.canonical+', Token="'+token+'"':'MediaBrowser Token="'+token+'"'):parsed.canonical;
    return {token,canonical,stripQuery};
}
// Reject duplicate JSON object keys ignoring case; avoids mismatches with ASP.NET model binding.
// Used only for the small trusted /Users/Me response; no upstream request bodies parsed.
export function jsonUnique(s, cap=524288) {
    if(typeof s!=='string' || s.length>cap || s.includes('\ufffd')) throw Error('json-size-or-utf8');
    let i=0;
    function ws(){while(i<s.length && /[ \t\r\n]/.test(s[i])) i++;}
    function str(){
        if(s[i]!=='"') throw Error('json-key');
        const st=i++;
        while(i<s.length){const c=s[i++];if(c==='\\')i++;else if(c==='"')return JSON.parse(s.slice(st,i));}
        throw Error('json-string');
    }
    function value(d){
        if(d>40) throw Error('json-depth'); ws();
        if(s[i]==='{') {
            i++;ws();let set=Object.create(null);
            if(s[i]==='}'){i++;return;}
            for(;;){ ws();let k=str().toLowerCase();if(k in set)throw Error('json-duplicate');set[k]=1;
                ws();if(s[i++]!==':')throw Error('json-colon');value(d+1);ws();let x=s[i++];if(x==='}')return;if(x!==',')throw Error('json-object'); }
        } else if(s[i]==='['){i++;ws();if(s[i]===']'){i++;return;}
            for(;;){value(d+1);ws();let x=s[i++];if(x===']')return;if(x!==',')throw Error('json-array');}
        } else if(s[i]==='"'){str();}
        else {const m=/^(?:true|false|null|-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)/.exec(s.slice(i)); if(!m)throw Error('json-value');i+=m[0].length;}
    }
    value(0);ws();if(i!==s.length) throw Error('json-tail');
    return JSON.parse(s);
}
export function cookie(r) {
    let result=null;
    for(const [name,v] of r.rawHeadersIn) if(name.toLowerCase()==='cookie') {
        if(v.length>8192) throw Error('cookie-size');
        for(const raw of v.split(';')) {
            const p=raw.trim();const i=p.indexOf('=');
            if(i<0)continue;
            if(p.slice(0,i)==='__Host-jfgw') {
                if(result!==null || !/^[a-f0-9]{48}$/.test(p.slice(i+1))) throw Error('cookie-ambiguous');
                result=p.slice(i+1);
            }
        }
    }
    return result;
}
