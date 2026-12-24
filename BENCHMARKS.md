# Benchmark protocol

The supplied Python stdlib harness compares two NGINX listeners in the same disposable Jellyfin v12.4 fixture. One forwards directly, the other applies this repository's access gate; no production server, real user, public Cloudflare edge or real media participates. Both use a fresh connection per GET and native NGINX proxy streaming without response buffering.

```sh
# Set the three pinned runtime paths from tests/README.md first.
JF_BENCH_MEDIA=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 benchmarks/run.py
```

The opt-in fixture creates an 18-second 1280×720 AVC moving test pattern, without audio, rather than a highly compressible solid-color clip. Full GETs and varying 64 KiB single-range reads run at concurrency 1 and 4, alternating two non-admin users with access to that film. After warm-up, the listener order is reversed halfway through each workload. Every request checks expected status, length and range metadata; functional tests separately verify actual bytes.

Measurements: client-observed first body byte (p50/p95), total request time (p50/p95), request and payload throughput. On Linux, master/worker CPU-time deltas and before/after summed RSS samples are collected from the actual fixture PID files. Shared RSS pages may be counted twice, RSS isn't peak, and system-wide CPU use is not inferred. No token, URL, library ID, cookie, credential hash or per-user request record is printed. Timings include connection setup and local loopback; they do not represent existing keepalives or a WAN/tunnel/TV. The range measurement is transport cost, not a decoder's seek latency. No cryptographic or policy fuzzing is performed.

## Measured results: same-host HTTP

Measured on the working NGINX/njs implementation immediately before the final narrow codec-selector and encoding-cleanup fixes (not a benchmark of final commit `55fe495`). The bench exercises direct file/Range and already-prepared TS requests, not cold PlaybackInfo capture or DELETE cleanup. No material change to those timed request paths was identified, so the recorded aggregates remain pre-final measurements rather than a claimed fresh final-snapshot run. Measured on Linux x86-64, Python 3.12.16, 9 logical CPUs visible (not an exclusive allocation), NGINX 1.30.9 and njs 1.0.3/QuickJS with two workers per listener, Jellyfin 12.4.0, stdlib HTTP/1.1. The source MP4 was 18,350,197 bytes (17.50 MiB). Each full-file pair had 12 requests **per listener**; each 64 KiB range pair had 30. Both listeners used cleartext loopback HTTP for these timing comparisons; actual browser functionality was separately tested over trusted TLS. No Cloudflare, TLS handshake, wide-area latency or production filesystem performance is represented.

| Request | Concurrent | Listener | TTFB p50 / p95 (ms) | Total p50 / p95 (ms) | Requests/s | MiB/s | NGINX CPU (s) | Max sampled sum RSS (MiB) |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| Full 17.50 MiB | 1 | Plain | 18.66 / 28.78 | 43.13 / 148.24 | 19.5 | 340.5 | 0.21 | 10.88 |
| Full 17.50 MiB | 1 | Gateway | 70.41 / 89.32 | 95.68 / 128.95 | 10.2 | 178.6 | 0.26 | 22.18 |
| Full 17.50 MiB | 4 | Plain | 21.42 / 43.98 | 70.11 / 225.78 | 35.9 | 628.3 | 0.16 | 10.88 |
| Full 17.50 MiB | 4 | Gateway | 84.33 / 111.47 | 135.17 / 273.30 | 20.8 | 363.1 | 0.22 | 25.18 |
| Range 64 KiB | 1 | Plain | 12.51 / 17.06 | 12.58 / 17.11 | 78.8 | 4.9 | 0.01 | 10.88 |
| Range 64 KiB | 1 | Gateway | 42.77 / 53.57 | 42.84 / 53.65 | 23.1 | 1.4 | 0.15 | 25.18 |
| Range 64 KiB | 4 | Plain | 21.15 / 55.14 | 21.20 / 55.17 | 148.1 | 9.3 | 0.00 | 10.88 |
| Range 64 KiB | 4 | Gateway | 85.60 / 112.92 | 85.68 / 112.99 | 42.5 | 2.7 | 0.15 | 26.80 |

At concurrency 1, median time to the first response byte increased **18.66 → 70.41 ms** for the full MP4 and **12.51 → 42.77 ms** for a range. Full-file throughput was **340.5 → 178.6 MiB/s**, versus **628.3 → 363.1 MiB/s** with four concurrent requests. These are service-time samples, not real-time playback or rendition limits: two fresh metadata decisions dominate small requests, and native NGINX streams media after authorization. Coarse 10 ms process CPU accounting can report 0.00 for short intervals; this does not mean zero CPU. CPU/RSS are NGINX only, **excluding** the extra work incurred by Jellyfin. Small sample sizes and a shared host make small differences (especially p95) noisy; on an earlier run of the same scenarios, median 1-client range TTFB was 7.88 → 39.15 ms. The two samples agree on direction, not a single universal overhead.

**Warm HLS transport:** the separate [HLS aggregate](benchmarks/results/hls-warm-http.json) exercised 24 real TS part GETs per listener against up to five already-generated parts at concurrency 2. Each listener returned 32,726,288 bytes. Plain NGINX served **101.47 requests/s** (0.237 s total), gateway **28.55 requests/s** (0.841 s). This measures repeated part request overhead under warmed conditions, **not** cold transcode startup, playback-device frame drops, bitrate adaptation or rendition-generation speed.

**Origin work counted, not inferred:** [the label-only count harness](benchmarks/count_origin.py) submitted five otherwise-identical authorized range requests per listener. The plain listener forwarded 5 media requests, with no separate validation; the gateway forwarded the same 5 media requests **plus 5 current-user and 5 item-permission lookups**. That is three origin operations per admitted direct range request in this setup. No positive authorization cache was used. This count is distinct from HLS or other route families.

[Full per-workload aggregates](benchmarks/results/loopback-http.json). To reproduce the two supplementary experiments:

```sh
tests/fixture/with-server.sh python3 benchmarks/count_origin.py
JF_BENCH_MEDIA=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 benchmarks/hls_rate.py
```

Not measured: sustained WAN throughput, TLS-session reuse, browser time-to-first-decoded-frame, NGINX proxy-thread occupancy at large loads, old client retransmits, decoders on actual mobile/TV, or Jellyfin/ffmpeg CPU delta. Rerun on a private staging copy with representative files and concurrency before sizing a deployment. Do not equate aggregate throughput on loopback with proof of production readiness.
