# Caddy vs NGINX identity-only: matched loopback HTTPS benchmark

Actual same-host, same-Jellyfin 12.4.0 instance, same silent 18-second 1280×720 AVC file (18,350,197 bytes / 17.50 MiB), alternating two permitted synthetic users. Plain Caddy native reverse_proxy without user checking, actual hardened guarded Caddy native reverse_proxy (Caddy 2.11.9, binary SHA-256 6c2fc8351b0fb135912a2d4a84676a549bd0b69f5fa709ca6289862163833883), and existing verified identity-only NGINX (1.30.9/njs 1.0.3, bundled JS SHA-256 9c59f3d260496e88cc6d9c645ac49f50f0d268ee2f76f5489ecffb41f94e9461). All requests used fresh TCP/verified TLS connections, HTTP/1.1 fixture client, native proxy streaming, no positive auth caching, no CDN. No production data. Measured platform Linux x86-64, Python 3.12.16, 9 logical CPUs visible.

Each complete GET workload comprises 12 requests per listener, each 64 KiB range workload 30. After warm-up, order is reversed halfway to reduce order bias. Status, body length and exact range metadata checked on every timing request. Separate independent integration verifies byte equality; separate count run avoids observer timing overhead.

| Listener | Actual upstream calls for 5 admitted ranges |
|---|---|
| Plain Caddy | 5 media, 0 current-user, 0 item |
| NGINX identity | 5 media, 5 current-user, 0 item |
| Caddy gate | 5 media, 5 current-user, 0 item |

Both guarded implementations perform exactly one fresh current-user check per admitted protected range without a positive allow cache or second item lookup.

## Measured HTTPS service times

| Request | Concurrent | Listener | TTFB p50 / p95 (ms) | Total p50 / p95 (ms) | Requests/s | MiB/s | Proxy CPU seconds | Max sampled sum RSS MiB |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| Full 17.50 MiB | 1 | Plain Caddy | 10.34 / 11.35 | 25.18 / 41.74 | 36.5 | 638.3 | 0.16 | 50.59 |
| Full 17.50 MiB | 1 | NGINX identity | 19.41 / 21.67 | 45.20 / 115.20 | 18.8 | 329.8 | 0.26 | 82.86 |
| Full 17.50 MiB | 1 | Caddy gate | 18.94 / 28.78 | 33.66 / 86.46 | 22.9 | 400.8 | 0.16 | 51.97 |
| Full 17.50 MiB | 4 | Plain Caddy | 18.98 / 28.87 | 59.30 / 99.87 | 54.5 | 954.2 | 0.18 | 51.22 |
| Full 17.50 MiB | 4 | NGINX identity | 30.65 / 54.76 | 138.33 / 263.89 | 23.6 | 413.7 | 0.27 | 83.98 |
| Full 17.50 MiB | 4 | Caddy gate | 33.89 / 52.91 | 71.23 / 299.65 | 27.8 | 485.9 | 0.21 | 54.09 |
| Range 64 KiB | 1 | Plain Caddy | 9.64 / 12.50 | 9.71 / 12.56 | 97.9 | 6.1 | 0.06 | 51.84 |
| Range 64 KiB | 1 | NGINX identity | 15.32 / 19.03 | 15.42 / 19.16 | 60.1 | 3.8 | 0.05 | 83.98 |
| Range 64 KiB | 1 | Caddy gate | 15.99 / 19.75 | 16.07 / 19.82 | 59.5 | 3.7 | 0.07 | 54.59 |
| Range 64 KiB | 4 | Plain Caddy | 12.80 / 17.29 | 13.01 / 17.41 | 274.6 | 17.2 | 0.06 | 53.09 |
| Range 64 KiB | 4 | NGINX identity | 23.66 / 28.97 | 23.78 / 30.27 | 152.4 | 9.5 | 0.06 | 84.36 |
| Range 64 KiB | 4 | Caddy gate | 23.40 / 60.48 | 23.71 / 67.93 | 104.6 | 6.5 | 0.09 | 55.47 |

For one client the additional guard cost was comparable: full median first byte plain / NGINX / Caddy **10.34 / 19.41 / 18.94 ms**, range **9.64 / 15.32 / 15.99 ms**. Four-concurrent full-file throughput was **954.2 / 413.7 / 485.9 MiB/s**. NGINX had higher four-concurrent range request rate (**152.4 vs Caddy gate 104.6 req/s**) and lower observed range p95 (**28.97 vs 60.48 ms**). This sample does not show a universally faster implementation.

Warm actual TS parts: each listener served 24 repeat GETs across up to five already-generated parts at concurrency 2, same total payload 32,726,288 bytes. Plain Caddy **130.97**, NGINX identity **77.65**, Caddy gate **81.73 req/s**. This measures warm authenticated part serving, not startup/transcoding speed or native client UX.

Process samples concern only proxy CPU and resident memory, not Jellyfin/ffmpeg or system costs. NGINX master and two workers use shared mapped pages which may count multiple times in summed RSS (observed up to ~84 MiB), while Caddy is a single multithreaded process (observed gate up to ~55 MiB). These are not unique/peak RAM. The Caddy executable contains Caddy itself; comparing its full binary size to a single njs bundle is not a like-for-like executable footprint comparison.

[Direct/Range aggregates](results/caddy-comparison-tls.json) · [Warm HLS aggregates](results/caddy-comparison-hls-tls.json). See [actual benchmark reproduction](../tests/CADDY.md#optional-matched-benchmark). No hosted CI or production changes. Not measured: TLS reuse, wide-area/network effects, tunnel or CDN, sustained large workloads, cold transcode startup, actual playback-device limits, or production hardware. Small samples and shared resources mean variability is substantial; the observed latency and throughput are directional evidence, not guaranteed capacity.
