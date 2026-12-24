/* Strict request interpretation for the tested Jellyfin 12.4 profile. No IO. */
const tokenRe = /^[a-fA-F0-9]{32}$/;
const idRe = /^(?:[a-fA-F0-9]{32}|[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12})$/;
export function uuid(s) { return typeof s === 'string' && idRe.test(s) ? s.replace(/-/g, '').toLowerCase() : null; }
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
export function query(uri) {
    const cut=uri.indexOf('?'); const out=Object.create(null);
    if(cut===-1) return out;
    const q=uri.slice(cut+1);
    if(q.length>32768) throw Error('query-size');
    if(!q) return out;
    const parts=q.split('&');
    if(parts.length>128) throw Error('query-count');
    for (const part of parts) {
        const i=part.indexOf('=');
        if(i<1) throw Error('query-pair');
        const raw=part.slice(0,i);
        if(!/^[a-zA-Z0-9_.-]+$/.test(raw)) throw Error('query-key');
        const k=raw.toLowerCase();
        const v=decodeURIComponent(part.slice(i+1).replace(/\+/g,' '));
        if(k in out || /[\u0000-\u001f\u007f]/.test(v)) throw Error('query-duplicate-or-control');
        out[k]=v;
    }
    return out;
}
export function parseAuth(header) {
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
    if('Token' in seen && !tokenRe.test(seen.Token)) throw Error('auth-token');
    return {token:seen.Token||null,canonical:'MediaBrowser '+Object.keys(seen).map(k=>k+'="'+seen[k]+'"').join(', ')};
}
export function credential(r,args) {
    const original=rawHeader(r,'authorization');
    const parsed=parseAuth(original);
    const ht=parsed.token;
    const qt=args.apikey;
    if(qt!==undefined && !tokenRe.test(qt)) throw Error('query-token');
    if('api_key' in args) throw Error('legacy-query');
    if(ht && qt && ht!==qt) throw Error('conflicting-token');
    const token=ht||qt||null;
    // Pinned strict profile: no legacy credential can independently authenticate.
    // Redundant identical legacy X-Emby-Token headers from clients are stripped upstream.
    for(const n of ['x-emby-token','x-mediabrowser-token']) {
        const v=rawHeader(r,n);
        if(v!==null && (!token || v!==token)) throw Error('legacy-conflict');
    }
    if(rawHeader(r,'x-emby-authorization')!==null) throw Error('legacy-auth');
    return {token,canonical:parsed.canonical};
}
// Reject duplicate JSON object keys ignoring case; avoids mismatches with ASP.NET model binding.
// Only used for small metadata bodies and a complete bounded PlaybackInfo response.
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
