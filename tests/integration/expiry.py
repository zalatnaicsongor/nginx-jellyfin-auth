#!/usr/bin/env python3
"""Prove the gateway's actual short-lived cookie mapping expires without expiring the origin session."""
import os, time
from support import auth, load, request, require, run_safely

def main():
    _,f=load(); base=os.environ["JF_GATEWAY"]
    require(os.environ.get("JF_TEST_COOKIE_TTL")=="2", "run with JF_TEST_COOKIE_TTL=2")
    viewer=f["accounts"]["viewer"]; poster="/Items/"+f["items"]["public"]["id"]+"/Images/Primary"
    fetch={"Origin":base,"Sec-Fetch-Site":"same-origin","Sec-Fetch-Mode":"cors"}
    st,headers,*_=request(base,"/Users/Me",{**fetch,**auth(viewer)})
    cookies=[x.split(";",1)[0] for x in headers.getall("set-cookie") if x.startswith("__Host-jfgw=")]
    require(st==200 and len(cookies)==1,"actual gateway must mint one fixture cookie")
    h={**fetch,"Cookie":cookies[0]}
    require(request(base,poster,h)[0]==200,"unexpired cookie must deliver the allowed poster")
    time.sleep(2.4)
    st,_,data,*_=request(base,poster,h)
    require(st in (401,403) and not data.startswith(b"\xff\xd8"),"expired cookie must deny without media")
    require(request(base,poster,auth(viewer))[0]==200,"origin session should remain valid")
    print("PASS actual gateway cookie expires while bearer session stays valid")
if __name__=="__main__":run_safely(main)
