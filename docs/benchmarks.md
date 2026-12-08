# Benchmarks

Results from real flights. Add the results of each new flight to this file.

## Flight 2, December 2026

Setup:

- Cabin Wi-Fi: Intelsat (AS22351). The egress was in Perth, Australia (Cloudflare site `PER`).
- Relay: Lightsail `ap-southeast-2` (Sydney), bundle `nano_3_2`, Ubuntu 24.04, BBR, 12 carriers,
  upstream commit `2922ebb`.
- Client: a macOS laptop, with the carriers through Wi-Fi and no full-tunnel VPN.
- "Direct" is `curl` through the cabin Wi-Fi, with the system DNS.
- One small HTTPS request from the laptop to the Sydney Region took about 690 ms.

### Quick benchmark: upstream `bin/satmux-bench`

The script sends 6 requests at the same time through ground fetch (port 8081). Then it sends the
same 6 requests direct.

![satmux-bench output: direct 2.54 s, ground fetch 1.32 s, 1.9 times faster](img/satmux-bench-flight2.png)

The header and footer text ("Inmarsat GX Ka-band", "$0.03/h EU VM") are fixed strings in the
upstream script. They do not describe this test.

| Run | Direct (6 sites) | Ground fetch (6 sites) | Speedup | TTFB change | Failures |
|---|---|---|---|---|---|
| 1 | 2.75 s | 2.12 s | 1.3 times | -16% | none |
| 2 (screenshot) | 2.54 s | 1.32 s | 1.9 times | -44% | none |

The two runs were 7 minutes apart. The difference shows how much the link changes.

### Full benchmark: `satmuxctl benchmark`

5 targets, 4 modes and 2 rounds, with one request at a time.
Each value is the median of 10 requests:

| Mode | TLS | Success | Median TTFB | Median total | 2 MB download |
|---|---|---|---|---|---|
| Direct | end to end | 10/10 | 1.76 s | 1.99 s | 5.2 Mbit/s |
| SOCKS5 | end to end | 10/10 | 1.73 s | 2.40 s | 5.8 Mbit/s |
| HTTP CONNECT | end to end | 10/10 | 1.95 s | 2.23 s | 6.5 Mbit/s |
| Ground fetch | ends on the relay | 10/10 | 0.80 s | 0.83 s | 15.2 Mbit/s (see the note) |

Median total time for each target, in seconds:

| Target | Direct | SOCKS5 | HTTP CONNECT | Ground fetch |
|---|---|---|---|---|
| GitHub API | 1.70 | 2.58 | 3.16 | 0.84 |
| PyPI JSON | 1.65 | 1.52 | 1.57 | 0.77 |
| Hacker News | 2.52 | 2.71 | 2.10 | 1.40 |
| Cloudflare trace | 1.84 | 1.90 | 2.53 | 0.74 |
| 2 MB download | 3.29 | 2.80 | 2.49 | 1.11 |

Results:

- Ground fetch was the fastest mode. Its median was 0.83 s, against
  1.99 s direct (2.4 times faster). It needs one satellite round trip,
  because the relay does DNS, TCP, TLS and HTTP on the ground.
- SOCKS5 and HTTP CONNECT keep TLS end to end. Browsers that use the SOCKS5 proxy use this path.
  On this flight, these two modes were not faster than direct for small requests. On the 2 MB
  download, they were 12% and 25% faster.
- The 2 MB test file contains only the character `0`, so zlib makes it very small. That is why
  ground fetch shows 15.2 Mbit/s, much more than the other modes. Files that are
  already compressed (zip, video, images) do not get this gain.
- A sample of two rounds is small. Use `--repeat 5` for a stronger result.

<details>
<summary>All 40 requests</summary>

```text
round 1 GitHub API        direct     1.54s ttfb  1.53s       5 KB
round 1 GitHub API        socks5     2.56s ttfb  2.56s       5 KB
round 1 GitHub API        connect    3.65s ttfb  3.65s       5 KB
round 1 GitHub API        ground     0.92s ttfb  0.91s       5 KB
round 1 PyPI JSON         direct     1.61s ttfb  1.49s     119 KB
round 1 PyPI JSON         socks5     1.51s ttfb  1.39s     119 KB
round 1 PyPI JSON         connect    1.58s ttfb  1.50s     119 KB
round 1 PyPI JSON         ground     0.80s ttfb  0.78s     119 KB
round 1 Hacker News       direct     2.73s ttfb  2.46s      32 KB
round 1 Hacker News       socks5     3.30s ttfb  3.28s      32 KB
round 1 Hacker News       connect    2.22s ttfb  2.09s      32 KB
round 1 Hacker News       ground     1.51s ttfb  1.51s      32 KB
round 1 Cloudflare trace  direct     1.56s ttfb  1.56s       0 KB
round 1 Cloudflare trace  socks5     2.39s ttfb  2.37s       0 KB
round 1 Cloudflare trace  connect    3.00s ttfb  3.00s       0 KB
round 1 Cloudflare trace  ground     0.78s ttfb  0.78s       0 KB
round 1 2 MB download     direct     4.12s ttfb  2.54s    1953 KB
round 1 2 MB download     socks5     3.20s ttfb  1.62s    1953 KB
round 1 2 MB download     connect    2.75s ttfb  1.47s    1953 KB
round 1 2 MB download     ground     0.86s ttfb  0.81s    1953 KB
round 2 GitHub API        direct     1.86s ttfb  1.86s       5 KB
round 2 GitHub API        socks5     2.61s ttfb  2.61s       5 KB
round 2 GitHub API        connect    2.67s ttfb  2.67s       5 KB
round 2 GitHub API        ground     0.76s ttfb  0.76s       5 KB
round 2 PyPI JSON         direct     1.68s ttfb  1.66s     119 KB
round 2 PyPI JSON         socks5     1.53s ttfb  1.50s     119 KB
round 2 PyPI JSON         connect    1.57s ttfb  1.53s     119 KB
round 2 PyPI JSON         ground     0.74s ttfb  0.72s     119 KB
round 2 Hacker News       direct     2.30s ttfb  2.06s      32 KB
round 2 Hacker News       socks5     2.13s ttfb  1.84s      32 KB
round 2 Hacker News       connect    1.98s ttfb  1.83s      32 KB
round 2 Hacker News       ground     1.30s ttfb  1.30s      32 KB
round 2 Cloudflare trace  direct     2.11s ttfb  2.11s       0 KB
round 2 Cloudflare trace  socks5     1.41s ttfb  1.41s       0 KB
round 2 Cloudflare trace  connect    2.06s ttfb  2.06s       0 KB
round 2 Cloudflare trace  ground     0.70s ttfb  0.70s       0 KB
round 2 2 MB download     direct     2.46s ttfb  1.59s    1953 KB
round 2 2 MB download     socks5     2.40s ttfb  1.47s    1953 KB
round 2 2 MB download     connect    2.23s ttfb  1.42s    1953 KB
round 2 2 MB download     ground     1.36s ttfb  1.32s    1953 KB
```

</details>
