// Jellyfin v12.4. This policy accepts a deliberately bounded, audited local-file profile.
// Input: upstream-forwarded URI, case-insensitive unique decoded query field names, exact values.
// The calling gateway MUST reject ambiguous raw paths/queries/credentials before classification.
import crypto from 'crypto';

const UUID_RE = /^[0-9a-f]{32}$|^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const UUID_P = '([0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})';
const IMG_P = '(primary|art|backdrop|banner|logo|thumb|disc|box|boxrear|screenshot|menu|chapter|profile)';
const U = UUID_P;
const rx = s => new RegExp('^' + s + '$');
const has = (o,k) => Object.prototype.hasOwnProperty.call(o,k);
function uuid(s) {
    if (typeof s !== 'string' || !UUID_RE.test(s)) return null;
    const normalized = s.toLowerCase().replace(/-/g,'');
    return normalized !== '00000000000000000000000000000000' ? normalized : null;
}
function list(s) { return s ? s.split(' ') : []; }
const b = s => /^(true|false)$/i.test(s);
const positive = s => /^[0-9]{1,10}$/.test(s) && Number(s) <= 2147483647;
const nonneg = s => /^(0|[1-9][0-9]{0,15})$/.test(s) && Number(s) <= Number.MAX_SAFE_INTEGER;
const index = s => s === '-1' || positive(s);
const ratio = s => /^[0-9]{1,10}(?:\.[0-9]{1,6})?$/.test(s);
const id = s => !!uuid(s);
const field = s => /^[A-Za-z0-9_-]{1,128}$/.test(s);
const codecs = s => /^[A-Za-z0-9_,.-]{1,256}$/.test(s);
const device = s => /^[A-Za-z0-9._+/=-]{1,256}$/.test(s);
const enumIn = entries => s => entries.includes(s.toLowerCase());
const credential = s => typeof s === 'string' && s.length > 0 && s.length <= 2048;
function check(args, fields, optionalApiKey=true) {
    for (const k of Object.keys(args)) {
        if (typeof args[k] !== 'string') return false;
        if (k === 'apikey' && optionalApiKey) { if (!credential(args[k])) return false; continue; }
        if (!has(fields,k) || !fields[k](args[k])) return false;
    }
    return true;
}
function validators(groups) {
    const m = Object.create(null);
    for (const [ks, v] of groups) for (const k of list(ks)) m[k] = v;
    return m;
}
const img = validators([
    ['width height maxwidth maxheight fillwidth fillheight quality blur unplayedcount imageindex',positive],
    ['percentplayed',ratio],['tag',field],['backgroundcolor foregroundlayer',s => /^[A-Za-z0-9#_-]{1,32}$/.test(s)],
    ['format',enumIn(['original','bmp','gif','jpg','jpeg','png','webp','avif','svg'])]
]);
const media = validators([
    ['mediasourceid playsessionid',id],
    ['tag',field], ['deviceid',device],
    ['static enableautostreamcopy allowvideostreamcopy allowaudiostreamcopy copytimestamps requireavc deinterlace requirenonanamorphic enablempegtsm2tsmode enableaudiovbrencoding enableadaptivebitratestreaming enabletrickplay alwaysburninsubtitlewhentranscoding breakonnonkeyframes',b],
    ['segmentlength minsegments audiosamplerate maxaudiobitdepth audiobitrate audiochannels maxaudiochannels width height maxwidth maxheight videobitrate maxrefframes maxvideobitdepth transcodingmaxaudiochannels cpucorelimit',positive],
    ['audiostreamindex videostreamindex subtitlestreamindex',index],
    ['starttimeticks actualsegmentlengthticks runtimeticks',nonneg],
    ['framerate maxframerate',ratio],
    ['segmentcontainer',enumIn(['ts','mp4','m4s'])],
    ['container',enumIn(['mp4','mkv','ts','webm','mov','avi','m4v','mp3','flac','aac','ogg','m4a','wav'])],
    ['videocodec audiocodec subtitlecodec profile transcodereasons',codecs],
    ['level',ratio],
    ['subtitlemethod',enumIn(['encode','embed','external','hls','drop'])],
    ['context',enumIn(['streaming'])],
    ['h264-level h264-profile h264-videobitdepth h264-rangetype h264-deinterlace hevc-level hevc-profile hevc-videobitdepth hevc-rangetype vp9-profile vp9-videobitdepth vp9-rangetype av1-profile av1-videobitdepth av1-level av1-rangetype ffv1-level ffv1-videobitdepth',codecs]
]);
// Local VOD negotiation. Unknown opaque parameters, LiveStreamId and arbitrary
// streamOptions dictionaries are intentionally not forwarded as approved media.
const playback = validators([
    ['userid mediasourceid',id],
    ['maxstreamingbitrate maxaudiochannels',positive],
    ['audiostreamindex subtitlestreamindex',index],['starttimeticks',nonneg],
    ['autoopenlivestream enabledirectplay enabledirectstream enabletranscoding allowvideostreamcopy allowaudiostreamcopy',b]
]);
const sub = validators([
    ['startpositionticks endpositionticks',nonneg],['copytimestamps addvtttimemap',b]
]);
const trick = validators([['mediasourceid',id]]);
const safePath = /^\/[A-Za-z0-9._\/-]*$/;
const safePrefs = rx('/displaypreferences/[a-z0-9_-]{1,128}');
const normalMediaType = s => s === 'video' || s === 'audio';
function mediaRoute(action,itemId,sourceId,sessionId,args,fields,extra={}) {
    const item = uuid(itemId), source = sourceId === undefined || sourceId === null ? null : uuid(sourceId);
    const session = sessionId === undefined || sessionId === null ? null : uuid(sessionId);
    if (!item || (sourceId != null && !source) || (sessionId != null && !session) || !check(args,fields)) return null;
    // A conservative first release only supports the item-named default source,
    // never a selector for some other item/version.
    if (source !== null && source !== item) return null;
    return {kind:'media',action,id:item,source,session,args,cookie:true,...extra};
}
function truthy(s) { return typeof s === 'string' && s.toLowerCase()==='true'; }
function ownUser(args,routeUser) {
    const a=has(args,'userid') ? uuid(args.userid) : null, r=routeUser===undefined ? null : uuid(routeUser);
    if ((has(args,'userid')&&!a) || (routeUser!==undefined&&!r) || (a&&r&&a!==r)) return false;
    return a||r||null;
}
function api(args, routeUser, action='api', cookie=false) {
    const uid=ownUser(args,routeUser);
    if (uid === false) return null;
    return {kind:'api',action,ownUser:uid,cookie};
}
// Enumerate concrete operation paths; NGINX serves reviewed static trees separately.
// Ordinary APIs delegate their item/collection permission checks to pinned upstream.
// Reject unsupported method, unsupported legacy alias and unknown route.
function classify(method,uri,args={}) {
    if (typeof method !== 'string' || typeof uri !== 'string' || !safePath.test(uri) || uri.includes('//') || uri.split('/').some(x=>x==='.'||x==='..') || !args || typeof args !== 'object') return null;
    const p=uri.toLowerCase(), get=method==='GET', head=method==='HEAD', read=get||head, post=method==='POST', del=method==='DELETE';
    const match=s=>p.match(rx(s));
    let m;
    if (get && ['/system/info/public','/system/ping','/users/public','/quickconnect/enabled','/branding/configuration','/branding/css','/branding/css.css','/getutctime'].includes(p))
        return check(args,{},false) ? {kind:'public',action:'bootstrap'} : null;
    if (get && p==='/branding/splashscreen') return check(args,{},false) || check(args,img,false) ? {kind:'public',action:'bootstrap'} : null;
    if (post && p==='/system/ping') return check(args,{},false) ? {kind:'public',action:'bootstrap'} : null;
    if (post && p==='/users/authenticatebyname') return check(args,{},false) ? {kind:'public',action:'login'} : null;
    // QuickConnect flow intentionally not enabled in the strict password-login profile.
    if ((m=match('/items/'+U+'/playbackinfo')) && (get||post)) {
        if (!check(args,playback) || !uuid(m[1])) return null;
        const source = has(args,'mediasourceid') ? uuid(args.mediasourceid) : null;
        const own=ownUser(args);
        if ((source && source!==uuid(m[1])) || own===false) return null;
        return {kind:'playback',action:'playback',id:uuid(m[1]),ownUser:own,source,session:null,args,cookie:false};
    }
    if (read && (m=match('/items/'+U+'/download')))
        return mediaRoute('download',m[1],null,null,args,{}, {cookie:false});
    if (read && (m=match('/items/'+U+'/images/'+IMG_P+'(?:/([0-9]{1,8}))?')))
        return mediaRoute('image',m[1],null,null,args,img,{imageType:m[2],imageIndex:m[3]===undefined?null:Number(m[3])});
    if (read && (m=match('/users/'+U+'/images/(primary|profile)(?:/0)?'))) {
        if (!check(args,img)) return null;
        return api(args,m[1],'userimage',true);
    }
    if (read && p==='/userimage' && check(args,img)) return api(args,undefined,'userimage',true);
    if (read && (m=match('/(videos|audio)/'+U+'/stream(?:[.](mp4|mkv|ts|webm|mov|avi|m4v|mp3|flac|aac|ogg|m4a|wav))?'))) {
        // Progressive transcoding without a captured mode/source binding is unapproved.
        if (!truthy(args.static)) return null;
        return mediaRoute('direct',m[2],args.mediasourceid,args.playsessionid,args,media,{mediaType:m[1]==='videos'?'video':'audio',container:m[3]||null});
    }
    if (read && (m=match('/(videos|audio)/'+U+'/(master|main)[.]m3u8'))) {
        if (!args.mediasourceid || !args.playsessionid || truthy(args.static) || (head&&m[3]!=='master')) return null;
        return mediaRoute('hls',m[2],args.mediasourceid,args.playsessionid,args,media,{mediaType:m[1]==='videos'?'video':'audio',hlsPart:m[3],container:null});
    }
    if (get && (m=match('/(videos|audio)/'+U+'/hls1/main/(-1|[0-9]{1,9})[.](ts|mp4|m4s)'))) {
        if (!args.mediasourceid || !args.playsessionid || truthy(args.static) || (m[3]==='-1'&&m[4]==='ts')) return null;
        return mediaRoute('hls',m[2],args.mediasourceid,args.playsessionid,args,media,{mediaType:m[1]==='videos'?'video':'audio',hlsPart:'segment',container:m[4]});
    }
    if (get && (m=match('/videos/'+U+'/'+U+'/subtitles/([0-9]{1,8})(?:/([0-9]{1,15}))?/stream[.](vtt|srt|ass|ssa|sub|sup|json|js)'))) {
        // Subtitle action has explicit route-owned selectors; query overrides are not allowed.
        return mediaRoute('subtitle',m[1],m[2],null,args,sub,{streamIndex:Number(m[3]),mediaType:'video'});
    }
    if (get && (m=match('/videos/'+U+'/trickplay/([0-9]{1,6})/(tiles[.]m3u8|[0-9]{1,8}[.]jpg)')))
        return mediaRoute('trickplay',m[1],args.mediasourceid,null,args,trick,{mediaType:'video'});
    if (get && (m=match('/videos/'+U+'/'+U+'/attachments/([0-9]{1,8})')))
        return mediaRoute('attachment',m[1],m[2],null,args,{}, {mediaType:'video',streamIndex:Number(m[3])});
    if (get && ['/users/me','/system/info','/system/endpoint','/items','/items/root','/items/latest','/items/suggestions','/userviews','/userviews/groupingoptions','/useritems/resume','/shows/nextup','/shows/upcoming','/movies/recommendations','/search/hints','/genres','/musicgenres','/artists','/artists/albumartists','/persons','/studios','/years','/localization/options','/localization/cultures','/localization/countries','/localization/parentalratings'].includes(p)) return api(args);
    if (get && (m=match('/users/'+U+'(?:/views|/groupingoptions|/items(?:/root|/latest|/resume)?|/suggestions)?'))) return api(args,m[1]);
    if (get && match('/items/'+U+'(?:/intros|/localtrailers|/specialfeatures|/ancestors|/similar|/collections)?')) return api(args);
    if (get && (m=match('/users/'+U+'/items/'+U+'(?:/intros|/localtrailers|/specialfeatures|/userdata)?'))) return api(args,m[1]);
    if (get && match('/(?:mediasegments|videos)/'+U+'(?:/additionalparts)?') && (p.startsWith('/mediasegments/') || p.endsWith('/additionalparts'))) return api(args);
    // The bitrate test returns generated random bytes (not library media); upstream size cap.
    if (get && p==='/playback/bitratetest') return check(args,validators([['size',s=>positive(s)&&Number(s)>=1&&Number(s)<=100000000]])) ? api(args) : null;
    // Read-only group listing is independently subject to the pinned upstream JoinGroup policy.
    if (get && p==='/syncplay/list') return check(args,{}) ? api(args) : null;
    if (get && match('/shows/'+U+'/(episodes|seasons)')) return api(args);
    if ((get||post) && safePrefs.test(p)) return api(args);
    if ((post||del) && match('/user(?:played|favorite)items/'+U)) return api(args);
    if ((post||del) && (m=match('/users/'+U+'/(?:played|favorite)items/'+U))) return api(args,m[1]);
    if ((get||post) && match('/useritems/'+U+'/userdata')) return api(args);
    if (post && ['/sessions/playing','/sessions/playing/progress','/sessions/playing/stopped'].includes(p))
        return check(args,{}) ? {kind:'report',action:'report',phase:p.split('/').pop(),cookie:false,args} : null;
    if (post && p==='/sessions/playing/ping')
        return check(args,validators([['playsessionid',id]])) && args.playsessionid
            ? {kind:'report',action:'report',phase:'ping',session:uuid(args.playsessionid),cookie:false,args} : null;
    // Never use the origin's device-only stop fallback. Require an owner-bound
    // issued transcoding session AND its exact recorded device.
    if (del && p==='/videos/activeencodings')
        return check(args,validators([['playsessionid',id],['deviceid',device]])) && args.playsessionid && args.deviceid
            ? {kind:'report',action:'report',phase:'cleanup',session:uuid(args.playsessionid),cookie:false,args} : null;
    if (post && ['/sessions/capabilities','/sessions/capabilities/full'].includes(p))
        return !has(args,'id') ? api(args) : null;
    if (post && ['/sessions/logout','/users/configuration'].includes(p)) return api(args,undefined,p==='/sessions/logout'?'logout':'api');
    if (post && (m=match('/users/'+U+'/configuration'))) return api(args,m[1]);
    // The pinned origin does its own authenticated WebSocket upgrade/session processing.
    // The gateway still requires an explicit validated current user credential.
    if (get && p==='/socket') return check(args,validators([['deviceid',field]])) ? api(args) : null;
    return null;
}
function meOf(user) { return user && (user.me||user); }
function policyOf(user) { const me=meOf(user); return me && me.Policy && me.Policy.IsDisabled===false ? me.Policy : null; }
function uidOf(user) { const u=meOf(user); return u && uuid(u.Id||u.id); }
function localSource(s,itemId) {
    return s && uuid(s.Id)===itemId && s.Type==='Default' && s.Protocol==='File' && s.IsRemote===false &&
        s.IsInfiniteStream===false && s.RequiresOpening===false && s.RequiresClosing===false &&
        (s.VideoType===undefined||s.VideoType===null||s.VideoType==='VideoFile') &&
        typeof s.Path==='string' && !/\.strm$/i.test(s.Path);
}
function defaultSource(info,itemId) {
    return info && !info.ErrorCode && Array.isArray(info.MediaSources) && info.MediaSources.length===1 && localSource(info.MediaSources[0],itemId) ? info.MediaSources[0] : null;
}
function sessionMatches(route,user,record) {
    return record && record.id===route.id && record.session===route.session &&
        record.owner===uidOf(user) && typeof user.digest==='string' && record.digest===user.digest &&
        Array.isArray(record.sources) && record.sources.length===1 && record.sources[0].id===route.id
        ? record.sources[0] : null;
}
// Process only upstream-issued relative URLs, never fetch a supplied URL. The nginx access
// gateway has independently authorized the requested item before capturing PlaybackInfo.
function parseIssuedHls(url,item,session,digest) {
    if (typeof url !== 'string' || url.length>8192) return null;
    const sep=url.indexOf('?'); if (sep<0) return null;
    const path=url.slice(0,sep), args=Object.create(null);
    try {
        for (const pair of url.slice(sep+1).split('&')) {
            const pos=pair.indexOf('='); if(pos<=0) return null;
            const key=decodeURIComponent(pair.slice(0,pos)).toLowerCase();
            if (has(args,key)) return null;
            args[key]=decodeURIComponent(pair.slice(pos+1).replace(/\+/g,' '));
        }
    } catch { return null; }
    const route=classify('GET',path,args);
    if (!route || route.action!=='hls'||route.hlsPart!=='master'||route.id!==item||route.session!==session||
        !args.segmentcontainer||!['mp4','ts'].includes(args.segmentcontainer.toLowerCase()) ||
        !args.apikey || crypto.createHash('sha256').update(args.apikey).digest('hex')!==digest) return null;
    // Keep only the bounded, non-secret issued query fields. Origin probe confirms all
    // normal TS/fMP4 descendants preserve these and only add segment timing metadata.
    delete args.apikey;
    return {container:args.segmentcontainer.toLowerCase(),mediaType:route.mediaType,deviceId:args.deviceid||null,query:args};
}
function bindPlayback(response,identity,requestedItemId) {
    const item=uuid(requestedItemId), owner=uuid(identity && identity.id), session=uuid(response&&response.PlaySessionId);
    const s=defaultSource(response,item);
    if (!item||!owner||!session||!s||typeof identity.digest!=='string'||!identity.digest) return null;
    const hls=parseIssuedHls(s.TranscodingUrl,item,session,identity.digest);
    return {id:item,session,owner,digest:identity.digest,sources:[{id:item,allowDirect:s.SupportsDirectPlay===true,
        allowRemux:s.SupportsDirectStream===true,allowTranscoding:s.SupportsTranscoding===true,hls}]};
}
function allowPlaybackRequest(route,item,user,body) {
    const pol=policyOf(user), owner=uidOf(user);
    if (!pol||pol.EnableMediaPlayback!==true||!owner||!item||uuid(item.Id)!==route.id||item.PlayAccess!=='Full'||!defaultSource(item,route.id)) return false;
    if (body===undefined||body===null) return true;
    if (typeof body!=='object'||Array.isArray(body)) return false;
    const checked=Object.create(null);
    for (const k of Object.keys(body)) {
        const ck=k.toLowerCase();
        if (has(checked,ck)) return false;
        checked[ck]=body[k];
        if (!['userid','mediasourceid','livestreamid','autoopenlivestream','maxstreamingbitrate','starttimeticks','audiostreamindex','subtitlestreamindex','maxaudiochannels','enabledirectplay','enabledirectstream','enabletranscoding','allowvideostreamcopy','allowaudiostreamcopy','alwaysburninsubtitlewhentranscoding','deviceprofile','isplayback'].includes(ck)) return false;
    }
    if (checked.userid!=null && uuid(checked.userid)!==owner) return false;
    if (checked.mediasourceid!=null && checked.mediasourceid!=='' && uuid(checked.mediasourceid)!==route.id) return false;
    if (checked.livestreamid!=null && checked.livestreamid!=='') return false;
    return true;
}
// Normalize only the body fields from the authenticated standard play-state reporting APIs.
// The origin rewrites SessionId to the current session; do not admit arbitrary job or item selectors.
function reportResource(route,body,binding) {
    if (!route || route.kind!=='report') return null;
    if (route.phase==='ping'||route.phase==='cleanup') {
        if (!binding||route.session!==binding.session||uuid(binding.id)!==binding.id) return null;
        if (route.phase==='cleanup') {
            const hls=Array.isArray(binding.sources)&&binding.sources.length===1&&binding.sources[0].hls;
            if (!hls||!hls.deviceId||hls.deviceId!==route.args.deviceid) return null;
        }
        return {...route,id:binding.id,source:binding.id,session:route.session};
    }
    if (!body||typeof body!=='object'||Array.isArray(body)) return null;
    const a=Object.create(null);
    const allowed=list('canseek item itemid sessionid mediasourceid audiostreamindex subtitlestreamindex ispaused ismuted positionticks playbackstarttimeticks volumelevel brightness aspectratio playmethod livestreamid playsessionid repeatmode playbackorder nowplayingqueue playlistitemid failed nextmediatype bufferedranges eventname maxstreamingbitrate playbackrate secondarysubtitlestreamindex shufflemode');
    for (const k of Object.keys(body)) {
        const ck=k.toLowerCase();
        if (has(a,ck)||!allowed.includes(ck)) return null;
        a[ck]=body[k];
    }
    const item=uuid(a.itemid), session=a.playsessionid==null||a.playsessionid===''?null:uuid(a.playsessionid);
    const source=a.mediasourceid==null||a.mediasourceid===''?item:uuid(a.mediasourceid);
    if (!item || source!==item || a.playsessionid!=null&&a.playsessionid!==''&&!session || a.livestreamid!=null&&a.livestreamid!=='' || a.item!=null) return null;
    if (a.nowplayingqueue!=null) {
        if (!Array.isArray(a.nowplayingqueue)||a.nowplayingqueue.length>128) return null;
        // A queue of multiple unrelated user-supplied item identifiers is outside the initial profile.
        for (const q of a.nowplayingqueue) {
            if (!q || typeof q!=='object'||Array.isArray(q)) return null;
            const keys=Object.keys(q);
            const ids=keys.filter(k=>k.toLowerCase()==='id');
            if (ids.length!==1||uuid(q[ids[0]])!==item) return null;
        }
    }
    if (a.playmethod!=null&&!['DirectPlay','DirectStream','Transcode'].includes(a.playmethod)) return null;
    if (!session&&a.playmethod!=null&&a.playmethod!=='DirectPlay') return null;
    return {...route,id:item,source,session,playMethod:a.playmethod||null};
}
function allowReport(resource,item,user,binding) {
    if (!resource||resource.kind!=='report'||!policyOf(user)||!item||uuid(item.Id)!==resource.id||
        item.PlayAccess!=='Full'||policyOf(user).EnableMediaPlayback!==true||!defaultSource(item,resource.id)) return false;
    return resource.session===null || !!sessionMatches(resource,user,binding);
}
function allowItem(route,item,user,playbackInfo,sessionRecord) {
    const pol=policyOf(user), owner=uidOf(user);
    if (!route||!item||!pol||!owner||uuid(item.Id)!==route.id) return false;
    if (route.action==='image') return true; // exact item visibility; origin selects that item's image.
    if (route.action==='download') return pol.EnableContentDownloading===true && item.CanDownload===true && !!defaultSource(item,route.id);
    // Require play permission for every byte-bearing VOD/associated-resource action.
    if (item.PlayAccess!=='Full'||pol.EnableMediaPlayback!==true) return false;
    const src=defaultSource(item,route.id), fresh=playbackInfo===undefined||playbackInfo===null?src:defaultSource(playbackInfo,route.id);
    if (!src||!fresh||route.source!==null&&route.source!==route.id) return false;
    if (route.mediaType && String(item.MediaType).toLowerCase()!==route.mediaType) return false;
    if (route.action==='direct') {
        if (!src.SupportsDirectPlay || !fresh.SupportsDirectPlay) return false;
        if (route.session!==null) {
            // The upstream may reuse a job by this identifier. Admit only the original
            // server-issued association to this exact user's credential and source.
            const binding=sessionMatches(route,user,sessionRecord);
            if (!binding||!binding.allowDirect) return false;
        }
        return true;
    }
    if (route.action==='hls') {
        const binding=sessionMatches(route,user,sessionRecord);
        // Initial profile requires both remux and transcode policy, so a change of codec/copy
        // controls can never enlarge the user's allowed playback modes. Not an entitlement override.
        if (pol.EnablePlaybackRemuxing!==true||
            pol.EnableAudioPlaybackTranscoding!==true||
            route.mediaType==='video'&&pol.EnableVideoPlaybackTranscoding!==true) return false;
        if (!binding||!(binding.allowTranscoding||binding.allowRemux)||!binding.hls||
            binding.hls.mediaType!==route.mediaType) return false;
        const h=binding.hls;
        if (route.args.segmentcontainer && route.args.segmentcontainer.toLowerCase()!==h.container) return false;
        if (route.container && route.container!==h.container && !(h.container==='mp4'&&route.container==='m4s')) return false;
        if (h.deviceId && route.args.deviceid!==h.deviceId) return false;
        if (!h.query || typeof h.query!=='object') return false;
        const expected=h.query, actual=route.args;
        for (const k of Object.keys(expected)) {
            if (!has(actual,k)) return false;
            if (k==='mediasourceid'||k==='playsessionid') {
                if (uuid(actual[k])!==uuid(expected[k])) return false;
            } else if (k==='audiocodec' && route.hlsPart!=='master' && actual[k]!==expected[k]) {
                // In v12.4 DynamicHlsHelper the output codec selected from the issued
                // list replaces that list on the child URI. Stock Web's actual FFV1→HLS
                // request verified aac,opus,flac -> aac. Never widen or substitute an
                // unissued codec. All HLS paths above require encode/remux permission.
                const allowed=expected[k].toLowerCase().split(',');
                if (allowed.length<=1 || !allowed.includes(actual[k].toLowerCase()) ||
                    !/^[A-Za-z0-9_.-]+$/.test(actual[k])) return false;
            } else if (actual[k]!==expected[k]) return false;
        }
        // Only ordinary segment timing metadata (added by the pinned server) may
        // appear on a descendant. Credentials are checked separately by the gateway.
        for (const k of Object.keys(actual)) {
            if (k==='apikey'||has(expected,k)) continue;
            if (route.hlsPart==='segment' && (k==='actualsegmentlengthticks'||k==='runtimeticks')) continue;
            return false;
        }
        return true;
    }
    if (route.action==='subtitle') return Array.isArray(src.MediaStreams)&&src.MediaStreams.some(x=>x && x.Type==='Subtitle' && x.Index===route.streamIndex);
    if (route.action==='attachment') return Array.isArray(src.MediaAttachments)&&src.MediaAttachments.some(x=>x&&x.Index===route.streamIndex);
    if (route.action==='trickplay') return true; // pinned item/source ID and play permission.
    return false;
}

export { classify, allowItem, bindPlayback, allowPlaybackRequest, reportResource, allowReport, uuid };
export default { classify, allowItem, bindPlayback, allowPlaybackRequest, reportResource, allowReport, uuid };
