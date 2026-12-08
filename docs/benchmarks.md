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

### Quick benchmark

`satmuxctl benchmark --quick` loads the 6 sites of upstream `bin/satmux-bench` at the same time. It
does this for each mode, one mode after the other.

![satmux-contrail quick benchmark: direct 2.80 s, SOCKS5 2.27 s, ground fetch 1.36 s for 6 sites](img/quick-benchmark.png)

Time to load the 6 sites at the same time, in the sequence of the runs (median of the rounds):

| Run | Tool | RTT (ping) | Direct | SOCKS5 | Ground fetch | Failures |
|---|---|---|---|---|---|---|
| 1 | upstream `bin/satmux-bench` | not measured | 2.75 s | not measured | 2.12 s (1.3 times) | 0 |
| 2 | upstream `bin/satmux-bench` | not measured | 2.54 s | not measured | 1.32 s (1.9 times) | 0 |
| 3 | `--quick`, 1 round | 709 ms | 2.33 s | 3.57 s (0.7 times) | 1.66 s (1.4 times) | 0 |
| 4 | `--quick`, 2 rounds (screenshot) | 947 ms | 2.80 s | 2.27 s (1.2 times) | 1.36 s (2.1 times) | 0 |

The four runs were in 27 minutes.

What the results show:

- Ground fetch was faster than direct in all four runs, 1.3 to 2.1 times. The relay does DNS, TCP,
  TLS and HTTP on the ground, so each request needs one satellite round trip. TLS ends on the
  relay, so do not use ground fetch for logins.
- SOCKS5 keeps TLS end to end, so it is the mode for browsers, apps and logins. Its result changed
  from run to run, from 0.7 to 1.2 times the direct speed. The laptop still does the TLS handshake
  with each site across the satellite. Thus a new connection needs about two satellite round trips,
  the same as direct.
- No request failed in any mode. The cabin proxy on this flight did not drop connections, so the
  reliability gain that upstream reports did not show here.
- In run 4 the link was slower (RTT 947 ms against 709 ms), and both satmux modes gained more
  against direct. This is one observation only.

### Full benchmark

`satmuxctl benchmark` sends one request at a time: 4 targets, 4 modes and 2 rounds. Each
value is the median of 8 requests:

| Mode | TLS | Success | Median TTFB | Median total | Against direct |
|---|---|---|---|---|---|
| Direct | end to end | 8/8 | 1.76 s | 1.77 s | 1.0 times |
| SOCKS5 | end to end | 8/8 | 2.11 s | 2.26 s | 0.8 times |
| HTTP CONNECT | end to end | 8/8 | 2.08 s | 2.14 s | 0.8 times |
| Ground fetch | ends on the relay | 8/8 | 0.78 s | 0.79 s | 2.2 times |

Median total time for each target, in seconds:

| Target | Direct | SOCKS5 | HTTP CONNECT | Ground fetch |
|---|---|---|---|---|
| GitHub API | 1.70 | 2.58 | 3.16 | 0.84 |
| PyPI JSON | 1.65 | 1.52 | 1.57 | 0.77 |
| Hacker News | 2.52 | 2.71 | 2.10 | 1.40 |
| Cloudflare trace | 1.84 | 1.90 | 2.53 | 0.74 |

This run also had a 2 MB download. Its test file was compressible, so it did not measure the link,
and it is not in these tables. The tool now uses a `.tar.gz` file.

<details>
<summary>All 32 requests</summary>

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
```

</details>
