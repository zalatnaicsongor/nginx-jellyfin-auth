# Identity-only performance comparison

The family identity-only design reduces each protected admission to **one** fresh bounded /Users/Me verification. It does not inspect item metadata, PlaybackInfo, playlist or media bodies, and NGINX remains the sole media streaming plane. There is no positive identity cache. Private volatile browser-cookie state only maps an opaque id to the existing bearer; it does not skip user revalidation.

## Matched measured local comparison

NGINX 1.30.9/njs 1.0.3, real Jellyfin 12.4.0, x86-64 disposable fixture, same 18-second synthetic silent 1280×720 AVC file (18,350,197 bytes), two NGINX worker processes per proxy; independent fresh HTTP loopback connections. Two warmups per listener. Strict comparison uses the unmodified archived policy from 575b8f4e09040253512ae29171aa312ce6ea920b. See [machine results](benchmarks/results/identity-comparison-http.json) and [HLS warm parts](benchmarks/results/identity-comparison-hls-http.json).

| Workload | Plain proxy | Archived strict | Identity-only |
|---|---:|---:|---:|
| Full file, 1 concurrent, p50 time to first byte (ms) | 11.34 | 51.65 | **25.29** |
| 64 KiB range, 1 concurrent, p50 first byte (ms) | 9.52 | 42.64 | **22.17** |
| Full file, 4 concurrent, throughput (MiB/s) | 814.1 | 441.5 | **780.4** |
| 64 KiB range, 4 concurrent, requests/s | 189.0 | 60.8 | **100.9** |
| Prepared warm TS parts, 2 concurrent, requests/s | 147.0 | 43.17 | **61.32** |
| Max sampled sum of NGINX process RSS across workloads (MiB) | 10.69 | 26.53 | **80.36** |

The simpler profile roughly halves median first-byte overhead versus the strict profile in the matched single-stream/range probe, while retaining one real fresh user lookup. The full four-concurrent throughput is materially closer to native baseline in this short run. One tradeoff is increased sampled sum RSS, probably due to the renderer's exact per-asset static location manifest. This is the sum of master/worker RSS, counting shared pages multiple times, not private or PSS memory; neither causality nor peak production memory is established. We deliberately retained precise static matching rather than risk a late public-prefix fallback or fragile optimization.

Workloads used 12 full-file or 30 range requests per listener/workload and 24 prepared TS parts. No TLS/network contribution or live transcoding encode cost is measured by prepared-parts comparison. These are brief controlled loopback measurements, not Cloudflare/WAN throughput, production capacity, or guaranteed latency. Reproduce with [the matched fixture instructions](tests/README.md#compare-plain-strict-and-identity-only-gateways).
