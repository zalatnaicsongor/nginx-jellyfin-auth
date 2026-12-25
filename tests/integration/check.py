#!/usr/bin/env python3
"""Positive/negative contract tests of OUR gateway. Run only inside isolated fixture wrappers.
No third-party endpoints, attack payloads or real credentials. This intentionally logs labels only.
"""
import json
import os
import secrets
from pathlib import Path
from urllib.parse import quote

from support import auth, load, loopback, request, require, run_safely, stream


def main():
    root, f = load()
    gate = os.environ["JF_GATEWAY"]; loopback(gate)
    require(gate != f["origin"], "gateway must be a separate fixture listener")
    accounts, films = f["accounts"], f["items"]
    viewer, restricted = accounts["viewer"], accounts["restricted"]
    film, private = films["public"], films["restricted"]
    loc = stream(film)
    checks = []

    def ok(condition, name):
        require(condition, name)
        checks.append(name)
        print("PASS " + name, flush=True)

    fixture_tokens = [a["token"].encode() for a in accounts.values()]
    media_prefixes = [x.read_bytes()[:32] for library in ("public", "restricted")
                      for x in (root/library).glob("*") if x.suffix in (".mp4",".jpg")]
    def rejected(response, name):
        # Must fail policy, not pass due to missing proxy, timeout, or infrastructure error.
        status, headers, body, *_ = response
        returned_headers = b"\n".join(v.encode("latin-1") for _,v in headers.pairs)
        ok(status in (400, 401, 403, 404, 405) and "content-range" not in headers
           and not any(p and p in body for p in media_prefixes)
           and not any(t in returned_headers or t in body for t in fixture_tokens), name)

    def org(path, account, method="GET", body=None):
        h = auth(account)
        if body is not None:
            h["Content-Type"] = "application/json"
        status, _, data, _, _ = request(f["origin"], path, h, method,
                                        json.dumps(body).encode() if body is not None else None)
        return status, json.loads(data) if data else None

    # Compare media to the bytes from the generated silent file, not to response length alone.
    movie = next((root/"public").glob("*.mp4")).read_bytes()
    chunks = [("0-127", movie[:128]), ("128-255", movie[128:256])]
    for label, expected in chunks:
        s, headers, data, _, _ = request(gate, loc, {**auth(viewer), "Range": "bytes="+label})
        ok(s == 206 and data == expected and headers.get("content-range") == f"bytes {label}/{len(movie)}",
           "authenticated byte range " + label)
    s, headers, data, *_ = request(gate, loc, auth(viewer), "HEAD")
    ok(s == 200 and not data and int(headers.get("content-length", "-1")) == len(movie),
       "authenticated HEAD length and empty body")
    cc=",".join(headers.getall("cache-control")).lower()
    ok("no-store" in cc and "public" not in cc, "protected response cache isolation")
    s, _, data, *_ = request(gate, loc, {"Range":"bytes=0-127", **auth(restricted)})
    ok(s == 206 and data == movie[:128], "restricted account may play its allowed item")
    rejected(request(gate, loc), "known item without credentials")
    rejected(request(gate, loc, {"Range":"bytes=0-127"}), "anonymous partial content denied")
    rejected(request(gate, loc, auth({"token":secrets.token_hex(16)})), "invalid session denied")
    # Identity-only deliberately inherits the origin's authenticated resource policy.
    # Prove ordinary visibility via the item DTO, not by implying a gateway media ACL.
    private_dto="/Items/"+private["id"]
    origin_status,*_=request(f["origin"],private_dto,auth(restricted))
    ok(origin_status in (401,403,404), "ordinary upstream item visibility denies restricted account")
    ok(request(gate,private_dto,auth(restricted))[0]==origin_status,
       "gateway preserves upstream item visibility decision")
    # Both credentials are real, but denote different synthetic principals. No ambiguous forwarding.
    rejected(request(gate, loc + "&ApiKey=" + quote(restricted["token"]), auth(viewer)),
             "conflicting credentials denied")
    download="/Items/"+film["id"]+"/Download"
    st, _, download_data, *_ = request(gate, download, auth(viewer))
    ok(st==200 and download_data==movie, "user with download grant receives exact file")
    origin_status,*_=request(f["origin"],download,auth(restricted))
    ok(origin_status in (401,403,404),"ordinary upstream download restriction")
    ok(request(gate,download,auth(restricted))[0]==origin_status,"gateway preserves upstream download decision")
    pic = "/Items/" + film["id"] + "/Images/Primary"
    s, _, data, *_ = request(gate, pic, auth(viewer))
    ok(s == 200 and data.startswith(b"\xff\xd8"), "authenticated poster returns fixture JPEG")
    rejected(request(gate, pic), "private artwork not public")
    ok(request(gate,"/Users/Me",auth(viewer))[0]==200,"explicit real-user identity")
    ok(request(gate,loc+"&ApiKey="+quote(viewer["token"]),{"Range":"bytes=0-127"})[0]==206,
       "query ApiKey carrying actual user session works")
    rejected(request(gate,"/Users/Me"),"protected identity route rejects anonymous request")
    rejected(request(gate,"/System/Info/Public/fixture-extra"),"public bootstrap exception is exact")
    rejected(request(gate,"/Users/AuthenticateByName",method="GET"),"login exception requires correct method")
    # Real server API key is a different credential type from a user session.
    key_endpoint="/Auth/Keys"
    ok(request(f["origin"],key_endpoint+"?App=IdentityFixture",auth(accounts["admin"]),"POST")[0]==204,
       "fixture creates disposable service API key")
    st,_,raw,*_=request(f["origin"],key_endpoint,auth(accounts["admin"]))
    ok(st==200,"fixture enumerates disposable API key")
    key=next(x["AccessToken"] for x in json.loads(raw)["Items"] if x.get("AppName")=="IdentityFixture")
    fixture_tokens.append(key.encode())
    ok(request(f["origin"],"/System/Info",auth({"token":key}))[0]==200,
       "real API key recognized by origin control")
    st_header=request(f["origin"],"/Users/Me",auth({"token":key}))[0]
    st_query=request(f["origin"],"/Users/Me?ApiKey="+quote(key))[0]
    ok(st_header==400 and st_query==400,"real origin API key fails /Users/Me in both credential forms")
    rejected(request(gate,"/System/Info",auth({"token":key})),"valid service API key not a real user session")
    rejected(request(gate,loc+"&ApiKey="+quote(key)),"service API key in query cannot authorize media")

    # Anonymous public bootstrap and ordinary sign-in; use fresh session to prove revocation.
    status, _, _, *_ = request(gate, "/System/Info/Public")
    ok(status == 200, "public bootstrap succeeds")
    cred = {"Username":viewer["username"],"Pw":viewer["password"]}
    status, _, data, *_ = request(gate, "/Users/AuthenticateByName", {
        "Content-Type":"application/json","Authorization":'MediaBrowser Client="GatewayQA", Device="Fixture", DeviceId="qa-signon", Version="1"'},
        "POST", json.dumps(cred).encode())
    ok(status == 200, "ordinary login succeeds")
    fresh = {"token":json.loads(data)["AccessToken"]}
    fixture_tokens.append(fresh["token"].encode())
    ok(request(gate, loc, {**auth(fresh),"Range":"bytes=0-127"})[0]==206, "fresh user session functions")
    browser={"Sec-Fetch-Site":"same-origin","Sec-Fetch-Mode":"cors","Origin":gate}
    st, hh, _, *_=request(gate,"/Users/Me",{**auth(fresh),**browser})
    cookies=[x for x in hh.getall("set-cookie") if x.startswith("__Host-jfgw=")]
    ok(st==200 and len(cookies)==1, "verified same-origin user receives one opaque cookie")
    parts=[x.strip() for x in cookies[0].split(";")]
    flags={x.lower() for x in parts[1:]}
    ok({"secure","httponly","samesite=strict","path=/"}.issubset(flags)
       and not any(x.startswith("domain=") for x in flags)
       and fresh["token"] not in parts[0], "browser cookie host-only, HttpOnly, SameSite and Secure")
    bc={**browser,"Cookie":parts[0]}
    fixture_tokens.append(parts[0].split("=",1)[1].encode())
    ok(request(gate,pic,bc)[0]==200,"same-origin cookie authorizes permitted user poster")
    rejected(request(gate,pic,{**bc,"Sec-Fetch-Site":"cross-site"}),"cross-site cookie use denied")
    rejected(request(gate,pic,{**bc,"Origin":"https://invalid.example"}),"nonmatching Origin denied")
    rejected(request(gate,pic,{**bc,**auth({"token":secrets.token_hex(16)})}),"invalid explicit token cannot fall back to cookie")
    rejected(request(gate,"/Sessions/Logout",bc,"POST"),"cookie cannot authorize state change")
    rejected(request(gate,loc,bc),"cookie fallback limited to read-only artwork, not arbitrary streaming")
    rejected(request(gate,"/Items",bc),"cookie fallback cannot authorize generic API")
    ok(org("/Sessions/Logout",fresh,"POST")[0] == 204, "fixture revokes a real user session")
    rejected(request(gate,pic,bc), "cookie backed by revoked session denied")
    rejected(request(gate, loc, auth(fresh)), "revoked session denied on next media request")
    # Disable the synthetic restricted user last; unrelated viewer must continue working.
    status, user = org("/Users/"+restricted["id"],accounts["admin"])
    ok(status == 200 and user.get("Policy") is not None, "fixture obtains own test user's policy")
    pol = user["Policy"]; pol["IsDisabled"]=True
    ok(org("/Users/"+restricted["id"]+"/Policy",accounts["admin"],"POST",pol)[0]==204,
       "fixture disables synthetic user")
    rejected(request(gate, loc, auth(restricted)), "disabled session denied")
    ok(request(gate, loc, {**auth(viewer),"Range":"bytes=0-127"})[0] == 206,
       "disabling one user does not prevent other valid playback")
    runtime=Path(os.environ["JF_GATEWAY_RUNTIME"]).resolve()
    require(runtime.is_relative_to(root) and runtime.name.startswith("gateway."),"log check bound to test runtime")
    logs=[p for p in runtime.rglob("*") if p.is_file() and (p.suffix==".log" or p.name=="stderr")]
    ok(bool(logs) and not any(t in p.read_bytes() for p in logs for t in fixture_tokens),
       "gateway test log sinks contain no fixture token")
    print(f"{len(checks)} checks including fixture setup assertions passed", flush=True)


if __name__ == "__main__":
    run_safely(main)
