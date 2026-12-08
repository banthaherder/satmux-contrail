# Benchmarks

Results from real flights. Add the results of each new flight to this file.

## How to get a clean result

- Stop other agents, sync apps (cloud drives, photo sync) and software updates on the laptop. They
  use the same seat bandwidth. The modes run one after the other, so a burst of other traffic
  changes the result of only one mode.
- Pause VPNs such as Tailscale and WireGuard.
- Use more rounds: `satmuxctl benchmark --quick --repeat 5`. Other passengers also change the link,
  so more rounds help more than a quiet laptop.

## Flight 2, December 2026

Setup:

- Cabin Wi-Fi: Intelsat (AS22351). The egress was in Perth, Australia (Cloudflare site `PER`).
- Relay: Lightsail `ap-southeast-2` (Sydney), bundle `nano_3_2`, Ubuntu 24.04, BBR, 12 carriers,
  upstream commit `2922ebb`.
- Client: a macOS laptop, with the carriers through Wi-Fi and no full-tunnel VPN.
- "Direct" is `curl` through the cabin Wi-Fi, with the system DNS.
- All runs on this page used Hacker News as one of the sites. It sometimes answered HTTP 503 to the
  relay, so the tool now uses Python Docs.

### Quick benchmark

`satmuxctl benchmark --quick` loads the 6 sites of upstream `bin/satmux-bench` at the same time. It
does this for each mode, one mode after the other.

![satmux-contrail quick benchmark, 5 rounds: direct 2.34 s, SOCKS5 2.41 s, ground fetch 1.35 s for 6 sites](img/quick-benchmark-flight2.png)

Time to load the 6 sites at the same time, in the sequence of the runs (median of the rounds):

| Run | Tool | RTT (ping) | Direct | SOCKS5 | Ground fetch | Failures |
|---|---|---|---|---|---|---|
| 1 | upstream `bin/satmux-bench` | not measured | 2.75 s | not measured | 2.12 s (1.3 times) | 0 |
| 2 | upstream `bin/satmux-bench` | not measured | 2.54 s | not measured | 1.32 s (1.9 times) | 0 |
| 3 | `--quick`, 1 round | 709 ms | 2.33 s | 3.57 s (0.7 times) | 1.66 s (1.4 times) | 0 |
| 4 | `--quick`, 2 rounds | 947 ms | 2.80 s | 2.27 s (1.2 times) | 1.36 s (2.1 times) | 0 |
| 5 | `--quick`, 5 rounds (screenshot) | 744 ms | 2.34 s | 2.41 s (1.0 times) | 1.35 s (1.7 times) | 0 |

The five runs were in 43 minutes.

What the results show:

- Ground fetch was faster than direct in all five runs, 1.3 to 2.1 times. The relay does DNS, TCP,
  TLS and HTTP on the ground, so each request needs one satellite round trip. TLS ends on the
  relay, so do not use ground fetch for logins.
- SOCKS5 keeps TLS end to end, so it is the mode for browsers, apps and logins. Its result changed
  from run to run, from 0.7 to 1.2 times the direct speed. In run 5, with 5 rounds, it was 1.0 times. The laptop still does the TLS handshake
  with each site across the satellite. Thus a new connection needs about two satellite round trips,
  the same as direct.
- No request failed in any mode. The cabin proxy on this flight did not drop connections, so the
  reliability gain that upstream reports did not show here.
- In run 4 the link was slower (RTT 947 ms against 709 ms), and both satmux modes gained more
  against direct. This is one observation only.

### Full benchmark

`satmuxctl benchmark` sends one request at a time: 5 targets, 4 modes and 2 rounds. The
download is a 1.95 MB `.tar.gz` file, so zlib cannot make it smaller.

Small requests (GitHub API, PyPI JSON, Hacker News, Cloudflare trace). Each value is the median of
8 requests:

| Mode | TLS | Success | Median TTFB | Median total | Against direct |
|---|---|---|---|---|---|
| Direct | end to end | 8/8 | 2.14 s | 2.36 s | 1.0 times |
| SOCKS5 | end to end | 8/8 | 2.08 s | 2.36 s | 1.0 times |
| HTTP CONNECT | end to end | 8/8 | 1.94 s | 2.27 s | 1.0 times |
| Ground fetch | ends on the relay | 8/8 | 0.77 s | 0.77 s | 3.0 times |

Median total time for each target, in seconds:

| Target | Direct | SOCKS5 | HTTP CONNECT | Ground fetch |
|---|---|---|---|---|
| GitHub API | 2.96 | 3.56 | 2.53 | 0.72 |
| PyPI JSON | 1.88 | 2.13 | 3.71 | 0.98 |
| Hacker News | 2.36 | 2.16 | 2.27 | 1.42 |
| Cloudflare trace | 2.71 | 2.51 | 1.41 | 0.72 |
| 2 MB download | 4.52 | 10.30 | 12.10 | 6.56 |

Download speed of the 1.95 MB file, in Mbit/s:

| Round | Direct | SOCKS5 | HTTP CONNECT | Ground fetch |
|---|---|---|---|---|
| 1 | 4.3 | 2.6 | 1.9 | 10.8 |
| 2 | 2.9 | 1.1 | 1.0 | 1.3 |

Results:

- Small requests: ground fetch was 3.0 times faster than direct (median 0.77 s against
  2.36 s). SOCKS5 and HTTP CONNECT were about the same as direct.
- Large download: satmux did not make it faster in a stable way. SOCKS5 and HTTP CONNECT were
  slower than direct in both rounds. Ground fetch was the fastest mode in round 1 and slow in round 2.
- All modes were slower in round 2. The link changes during a flight, so use more rounds.

Large downloads, more data:

- A second full run gave the same result. Through satmux, the 1.9 MB file came down at 1.0 to 1.3
  Mbit/s in all modes, against 2.6 to 3.8 Mbit/s direct.
- Upstream `bin/satmux-get` splits a download into 8 streams. It got 2.4 Mbit/s, against 2.7 Mbit/s
  direct at the same time.
- Thus one satmux stream is slow, and parallel streams come close to direct, but they are not faster.
  The cause is not known. A possible cause: the cabin network limits each long connection on a port
  that is not 443.

<details>
<summary>All 40 requests</summary>

```text
round 1 GitHub API        direct     4.13s ttfb  4.13s       5 KB
round 1 GitHub API        socks5     4.71s ttfb  4.71s       5 KB
round 1 GitHub API        connect    2.75s ttfb  2.75s       5 KB
round 1 GitHub API        ground     0.70s ttfb  0.70s       5 KB
round 1 PyPI JSON         direct     1.54s ttfb  1.46s     119 KB
round 1 PyPI JSON         socks5     1.42s ttfb  1.39s     119 KB
round 1 PyPI JSON         connect    1.57s ttfb  1.47s     119 KB
round 1 PyPI JSON         ground     0.81s ttfb  0.80s     119 KB
round 1 Hacker News       direct     2.29s ttfb  2.04s      31 KB
round 1 Hacker News       socks5     2.02s ttfb  1.85s      31 KB
round 1 Hacker News       connect    2.23s ttfb  1.94s      31 KB
round 1 Hacker News       ground     1.42s ttfb  1.42s      31 KB
round 1 Cloudflare trace  direct     2.54s ttfb  2.54s       0 KB
round 1 Cloudflare trace  socks5     2.05s ttfb  2.05s       0 KB
round 1 Cloudflare trace  connect    1.40s ttfb  1.40s       0 KB
round 1 Cloudflare trace  ground     0.74s ttfb  0.74s       0 KB
round 1 2 MB download     direct     3.63s ttfb  3.12s    1905 KB
round 1 2 MB download     socks5     5.89s ttfb  5.12s    1905 KB
round 1 2 MB download     connect    8.28s ttfb  7.80s    1905 KB
round 1 2 MB download     ground     1.44s ttfb  0.79s    1905 KB
round 2 GitHub API        direct     1.79s ttfb  1.79s       5 KB
round 2 GitHub API        socks5     2.41s ttfb  2.41s       5 KB
round 2 GitHub API        connect    2.31s ttfb  2.31s       5 KB
round 2 GitHub API        ground     0.74s ttfb  0.74s       5 KB
round 2 PyPI JSON         direct     2.22s ttfb  2.13s     119 KB
round 2 PyPI JSON         socks5     2.83s ttfb  2.12s     119 KB
round 2 PyPI JSON         connect    5.85s ttfb  5.13s     119 KB
round 2 PyPI JSON         ground     1.15s ttfb  0.92s     119 KB
round 2 Hacker News       direct     2.43s ttfb  2.16s      31 KB
round 2 Hacker News       socks5     2.30s ttfb  2.05s      31 KB
round 2 Hacker News       connect    2.31s ttfb  1.93s      31 KB
round 2 Hacker News       ground     1.43s ttfb  1.43s      31 KB
round 2 Cloudflare trace  direct     2.89s ttfb  2.89s       0 KB
round 2 Cloudflare trace  socks5     2.97s ttfb  2.97s       0 KB
round 2 Cloudflare trace  connect    1.42s ttfb  1.42s       0 KB
round 2 Cloudflare trace  ground     0.70s ttfb  0.70s       0 KB
round 2 2 MB download     direct     5.42s ttfb  4.47s    1905 KB
round 2 2 MB download     socks5    14.71s ttfb  3.71s    1905 KB
round 2 2 MB download     connect   15.93s ttfb  5.04s    1905 KB
round 2 2 MB download     ground    11.69s ttfb  0.87s    1905 KB
```

</details>

## Flight 3, December 2026

Setup:

- Cabin Wi-Fi: Intelsat (AS22351). The internet exit moved during the flight: Honolulu, then Perth, then
  Tokyo. The relay was in Oregon for the Honolulu exit and in Sydney for the Perth exit.
- Relays: Lightsail `nano_3_0` (Oregon) and `nano_3_2` (Sydney), Ubuntu 24.04, BBR, 12 carriers.
- The quick benchmark used npm registry and Python Docs in place of the GitHub API and Hacker News.
  Run 3 still used the GitHub API, and its 5 failures for each satmux mode are GitHub's limit of 60
  requests per hour per IP without a token.

### Quick benchmark

Time to load the 6 sites at the same time (median of 5 rounds):

| Run | Exit | Relay | Port | Rotation | RTT (ping) | Direct | SOCKS5 | Ground fetch | Failures |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Honolulu | Oregon | 8444 | off | 799 ms | 2.15 s | 2.01 s (1.1 times) | 1.02 s (2.1 times) | 0 |
| 2 | Honolulu | Oregon | 443 | off | 1472 ms | 2.93 s | 2.63 s (1.1 times) | 1.40 s (2.1 times) | 0 |
| 3 | Honolulu | Oregon | 443 | 2 MB / 2 min | 770 ms | 2.44 s | 2.30 s (1.1 times) | 1.28 s (1.9 times) | 10 |
| 4 | Perth | Oregon (wrong place) | 8444 | 2 MB / 2 min | 767 ms | 1.73 s | 2.36 s (0.7 times) | 1.13 s (1.5 times) | 0 |
| 5 (screenshot) | Perth | Sydney | 8444 | 2 MB / 2 min | 677 ms | 1.80 s | 1.57 s (1.2 times) | 0.82 s (2.2 times) | 0 |

### Full benchmark: downloads

Download of the 1.9 MB `.tar.gz` file, 5 rounds for each run, Oregon relay and Honolulu exit. A download
is "capped" when it is slower than 2 Mbit/s. Speeds are medians in Mbit/s:

| Run | Capped satmux downloads | Direct | SOCKS5 | HTTP CONNECT | Ground fetch |
|---|---|---|---|---|---|
| 8444, rotation off | 3 of 15 | 4.1 | 4.2 | 3.8 | 13.2 |
| 443, rotation off | 11 of 15 | 3.5 | 1.1 | 1.1 | 1.3 |
| 443, rotation 4 MB / 5 min (mostly after the run) | 6 of 15 | 3.8 | 2.1 | 2.7 | 9.9 |
| 443, rotation 2 MB / 2 min | 1 of 15 | 3.5 | 4.0 | 3.5 | 10.4 |
| 443, rotation 2 MB / 2 min, again | 0 of 15 | 3.8 | 3.9 | 3.4 | 8.4 |

### What flight 3 shows

- Fresh carriers are fast: ground fetch downloaded the 1.9 MB file at 8 to 14 Mbit/s, 2 to 3 times
  faster than direct. After some use, a carrier became slow (about 1 Mbit/s) while new direct
  connections stayed fast. Rotation (a new carrier after 2 MB or 2 minutes, when idle) kept almost all
  downloads fast: 1 capped download in 30.
- Port 443 did not help. Without rotation, more downloads were capped on port 443 than on port 8444.
- The relay must be near the internet exit. When the exit moved to Perth with the relay in Oregon,
  SOCKS5 was 0.7 times as fast as direct. With the relay in Sydney, it was 1.2 times as fast.
- With the relay in the correct place and rotation on (run 5), ground fetch was 2.2 times faster than
  direct, SOCKS5 was 1.2 times faster, and no request failed.
