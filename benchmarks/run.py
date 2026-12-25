#!/usr/bin/env python3
"""Compare streaming via two local NGINX listeners in the same seeded test session.
All data are silent synthetic fixtures. Output contains measurements, never request URLs or tokens.
"""
import concurrent.futures
import json
import math
import os
from pathlib import Path
import platform
import statistics
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tests"/"integration"))
from support import auth, load, loopback, request, require, run_safely, stream  # noqa: E402


def process_usage(pidfile, single_process_ok=False):
    """Sample exact nginx master/workers if the launcher exposes a PID file; no host-wide estimates."""
    if not pidfile:
        return None
    try:
        p = int(Path(pidfile).read_text().strip())
        files = [Path("/proc")/str(p)]
        try:
            children=(files[0]/"task"/str(p)/"children").read_text().split()
        except FileNotFoundError:
            # Some container procfs implementations omit task/children, but expose PPid in stat.
            children=[]
            for stat in Path("/proc").glob("[0-9]*/stat"):
                try:
                    fields=stat.read_text().rsplit(")",1)[1].split()
                    if int(fields[1])==p: children.append(stat.parent.name)
                except (OSError,ValueError,IndexError): continue
        if not children and not single_process_ok: return None  # NGINX expects workers
        files += [Path("/proc")/c for c in children]
        cpu = 0; rss=0
        for proc in files:
            fs=(proc/"stat").read_text().rsplit(")",1)[1].split()
            cpu += (int(fs[11])+int(fs[12]))/os.sysconf("SC_CLK_TCK")
            rss += int(fs[21])*os.sysconf("SC_PAGE_SIZE")
        return {"processes":len(files),"cpu_seconds":cpu,"sum_rss_mib":rss / (1024**2)}
    except (OSError,ValueError,IndexError):
        return None


def main():
    root, f = load()
    urls = {"baseline":os.environ["JF_BASELINE"]}
    if os.environ.get("JF_STRICT_GATEWAY"):urls["strict_gateway"]=os.environ["JF_STRICT_GATEWAY"]
    if os.getenv("JF_NGINX_GATEWAY"):urls["nginx_gateway"]=os.environ["JF_NGINX_GATEWAY"]
    urls["gateway"]=os.environ["JF_GATEWAY"]
    [loopback(x) for x in urls.values()]
    require(len(set([f["origin"],*urls.values()]))==len(urls)+1, "distinct fixture listeners required")
    require(len({loopback(x).scheme for x in urls.values()})==1,"baseline/gateway protocol mismatch")
    item=f["items"]["public"]; path=stream(item)
    size=next((root/"public").glob("*.mp4")).stat().st_size
    require(size >= 2<<20,"set JF_BENCH_MEDIA=1 for meaningful throughput samples")
    account=[f["accounts"]["viewer"],f["accounts"]["restricted"]]
    result={"fixture":"18 s synthetic 1280x720 H.264 AVC; no audio","size_bytes":size,
            "platform":platform.machine(),"python":platform.python_version(),"n_cpu_visible":os.cpu_count(),
            "clock":"perf_counter_ns","connection":"fresh TCP per request","warmup_requests_per_listener":2,
            "baseline":"plain Caddy media proxy" if os.getenv("JF_TEST_IMPLEMENTATION")=="caddy" else "same NGINX media proxy without njs authorization","protocol":loopback(urls["gateway"]).scheme,"workloads":[]}
    def one(name, mode, i):
        h=auth(account[i%2]); expected=size
        if mode=="seek_64k":
            start=min(max(0,size-65536), ((i*1048573) % (size-65536)))
            end=start+65535
            h["Range"]=f"bytes={start}-{end}"; expected=65536
        status,meta,body,ttfb,total=request(urls[name],path,h)
        require(len(body)==expected and status==(206 if mode=="seek_64k" else 200),
                "benchmark request unsuccessful ("+name+"/"+mode+")")
        if mode=="seek_64k":
            require(meta.get("content-range")==f"bytes {start}-{end}/{size}","incorrect seek range")
        return len(body),ttfb,total
    for name in urls:
        for i in range(2): one(name,"seek_64k",i)
    def pct95(v):return sorted(v)[math.ceil(.95*len(v))-1]
    for mode,n in [("full",12),("seek_64k",30)]:
        for workers in [1,4]:
            # Interleaved order pairs reduce systematic drift. Sample both users at both listeners.
            samples={k:[] for k in urls}; wall={k:0. for k in urls}
            cpu={k:0. for k in urls}; rss={k:[] for k in urls}; measured_cpu={k:True for k in urls}
            for repeat in range(2):
                for name in (list(urls) if repeat==0 else list(reversed(urls))):
                    pidfile=os.environ.get("JF_"+name.upper()+"_PID_FILE") or os.environ.get("JF_"+name.upper()+"_NGINX_PID_FILE")
                    one_proc=os.getenv("JF_TEST_IMPLEMENTATION")=="caddy" and name in ("baseline","gateway")
                    before=process_usage(pidfile,one_proc)
                    tic=time.perf_counter()
                    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                        samples[name]+=list(pool.map(lambda i:one(name,mode,i),range(n//2)))
                    wall[name]+=(time.perf_counter()-tic)
                    after=process_usage(pidfile,one_proc)
                    if before and after:
                        cpu[name]+=after["cpu_seconds"]-before["cpu_seconds"]; rss[name]+=[before["sum_rss_mib"],after["sum_rss_mib"]]
                    else: measured_cpu[name]=False
            for name in urls:
                values=samples[name]; sizes,tt,tot=zip(*values)
                result["workloads"].append(dict(listener=name,mode=mode,workers=workers,requests=len(values),
                    req_per_sec=round(len(values)/wall[name],1),mib_per_sec=round(sum(sizes)/(1024**2)/wall[name],1),
                    ttfb_p50_ms=round(statistics.median(tt),2),ttfb_p95_ms=round(pct95(tt),2),
                    total_p50_ms=round(statistics.median(tot),2),total_p95_ms=round(pct95(tot),2),
                    proxy_cpu_s=round(cpu[name],3) if measured_cpu[name] else None,
                    max_sampled_sum_rss_mib=round(max(rss[name]),2) if rss[name] else None))
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__=="__main__":
    run_safely(main)
