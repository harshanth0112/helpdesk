# Before/after production metrics — 2026-12-02

## Reproduction

Windows, Vite 8.3.8 production build, `vite preview` at `http://127.0.0.1:5191`, installed Chrome headless, one browser context per viewport, 1440×900 and 390×844, local network, no CPU/network throttling, empty browser cache for the first visit and same-context revisit for warm cache. Command: `$env:QA_BASE_URL='http://127.0.0.1:5191'; $env:CHROME_PATH='C:/Program Files/Google/Chrome/Application/chrome.exe'; node tests/performance-audit.mjs`. Measurements are single runs, so small timing differences are noise, not statistical proof.

| Login measure | Before | After |
| --- | ---: | ---: |
| Production initial JS, raw | 943.51 KB, one file | ~346.5 KB, entry + shared icon runtime + login/icons |
| Production initial JS, gzip | 266.48 KB | ~114.5 KB (sum of loaded chunks) |
| Production CSS, raw/gzip | 63.71 / 12.53 KB | 63.81 / 12.55 KB |
| Desktop cold responses / transfer | 5 / 280,481 B | 10 / 131,455 B |
| Desktop cold DOMContentLoaded / load | 155 / 157 ms | 144 / 145 ms |
| Desktop warm responses / transfer | 5 / 1,500 B | 10 / 3,000 B |
| Desktop warm DOMContentLoaded / load | 26 / 27 ms | 24 / 25 ms |
| Mobile 390 cold responses / transfer | 5 / 280,481 B | 10 / 131,455 B |
| Mobile 390 cold DOMContentLoaded / load | 162 / 164 ms | 107 / 109 ms |
| Mobile 390 warm DOMContentLoaded / load | 56 / 56 ms | 39 / 39 ms |
| Mobile 390 cold LCP / CLS | 364 ms / 0 | 472 ms / 0 |

The 390 LCP difference is from single local runs and does not establish a regression. Desktop LCP was not reported by this observer. INP requires interaction and is NOT TESTED. `transferBytes` is the browser Performance API transfer size sum, including response headers; server `Content-Length` is absent for compressed responses.

## After-only slow mobile emulation

Chrome CDP: 4× CPU slowdown, 150 ms latency, 200,000 B/s download, 93,750 B/s upload. These values emulate conditions; they are not physical-device measurements.

| Width | Cold DCL / load / LCP | Warm DCL / load / LCP | CLS |
| --- | --- | --- | ---: |
| 320 px | 1,156 / 1,164 / 2,188 ms | 426 / 427 / 872 ms | 0 |
| 360 px | 1,132 / 1,134 / 1,736 ms | 432 / 432 / 924 ms | 0 |
| 390 px | 1,146 / 1,147 / 1,756 ms | 442 / 443 / 916 ms | 0 |
| 414 px | 1,153 / 1,155 / 1,780 ms | 432 / 433 / 944 ms | 0 |
| 768 px | 1,637 / 1,639 / unavailable | 682 / 683 / 1,220 ms | 0 |

The 768 px cold LCP observer returned no entry. Do not interpret it as a zero or a pass. On this preview, CSS/JS responses were gzip encoded and warm visits revalidated with 304; deployed hosting policy is unverified.
