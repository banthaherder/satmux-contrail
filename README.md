# satmux-contrail

A temporary [satmux](https://github.com/Th0rgal/satmux) relay on AWS Lightsail for satellite Wi-Fi on
flights. Like a contrail, it is there for one flight only. One command creates the relay and starts
the local client. One command stops the client and deletes the relay. If you forget, the relay deletes
itself at the end of its TTL.

![satmux-contrail quick benchmark on a flight, 5 rounds: direct 1.80 s, SOCKS5 1.57 s, ground fetch 0.82 s for 6 sites](docs/img/quick-benchmark.png)

Flight 3, Intelsat Wi-Fi, 5 rounds, with the relay near the internet exit and carrier rotation on:
ground fetch loaded 6 sites 2.2 times faster than direct. SOCKS5 keeps TLS end to end, and it was 1.2
times faster. No request failed. See [Benchmarks](docs/benchmarks.md).

Is it worth it? Results from three flights, all with Intelsat Wi-Fi:

| Use | Speed against direct | Limit |
|---|---|---|
| Ground fetch (`127.0.0.1:8081`): curl, scripts, API calls, `satmux-get` | About 2 times on small requests, 2 to 3 times on downloads | TLS ends on the relay, so use it for public data only. Each tool must use port 8081. |
| SOCKS5 or system proxy (browser, apps, logins) | 1.0 to 1.2 times | A small gain. |
| Reliability | No gain seen | Direct traffic did not fail on these flights. |

Two conditions are necessary. The relay must be near the current internet exit: a relay in the wrong
place made SOCKS5 0.7 times as fast as direct. Carrier rotation must be on: without it, most downloads
stopped at about 1 Mbit/s. The default rotation and [dual relays](#dual-relays) satisfy both conditions.

satmux is by Thomas Marchand ([Th0rgal](https://github.com/Th0rgal)). This project is a wrapper that
deploys and controls it. See [Credits](#credits).

This is a proof of concept, and it is not a VPN. Read [Security](#security) before you send sensitive
traffic through it.

## Status

Tests in December 2026 on three flights with Intelsat (AS22351) Wi-Fi:

| Item | Result |
|---|---|
| `terraform fmt`, `validate`, `init`, `apply`, `destroy` | Done (AWS provider 6.73.0). |
| `satmuxctl up` as one command | Done. London in 92 s, Sydney in about 100 s. |
| `satmuxctl down` | Done. The cabin Wi-Fi stopped during one `down`. It kept the state, and the next `down` completed. |
| Host key check on the first SSH connection | Done. No trust on first use. |
| `satmuxctl test` | 13/13 checks pass on two relays. |
| `satmuxctl benchmark-regions`, `status`, `resolve`, `cleanup` (scan) | Done. |
| TTL order (schedule before the instance on create, after it on destroy) | Done. |
| `satmuxctl benchmark --quick` and upstream `bin/satmux-bench` (Sydney relay) | Ground fetch 1.3 to 2.1 times faster than direct in 5 runs. SOCKS5 0.7 to 1.2 times (1.0 times in the run with 5 rounds). No failures. See [Benchmarks](docs/benchmarks.md). |
| `satmuxctl benchmark` (Sydney relay, one request at a time) | Small requests: ground fetch 3.0 times faster than direct, SOCKS5 and HTTP CONNECT about the same. A 1.9 MB download was not faster in a stable way. See [Benchmarks](docs/benchmarks.md). |
| Carrier rotation, 2 MB or 2 minutes (flight 3) | Capped downloads fell from 11 of 15 to 1 of 30. Fresh carriers downloaded 2 to 3 times faster than direct. |
| Relay on port 443 (flight 3) | No gain. |
| `satmuxctl dual up` (flight 3, Sydney and Oregon) | Done. The front chose the faster relay. When the exit moved to Tokyo, SOCKS5 and HTTP went direct (the relays were 307 ms slower), and the 10-minute fallback wait for a Tokyo relay started. A full rebuild is not seen yet. |
| TTL schedule deletes the instance | Not seen yet. Each session ended with `down` before its TTL. |
| `proxy on/off`, `refresh-firewall`, `extend`, `cleanup --delete` | Not done (`extend`: checked with `terraform plan` only). |
| IPv6 (`dualstack`), Linux client | Not done. |

To see the TTL schedule delete an instance, do this on the ground. It takes about 20 minutes and
costs less than $0.01:

```bash
./satmuxctl up --ttl 15m    # then wait 15 minutes: the schedule must delete the instance
./satmuxctl status          # after 15 minutes: the instance must show as not found
./satmuxctl down            # removes the rest and reconciles the state
./satmuxctl cleanup         # must find nothing
```

### Network findings

- The egress is not near the aircraft. On flight 1, it was in Perth, Australia, for the full flight.
  On flight 2, it was in Europe, and it moved to Perth during the flight. The public IP changed with it.
- When the public IP changed, all 12 carriers closed and connected again without help. The satmux port
  is open to all IPs, so the proxies continued to work. The SSH rule allows only the old IP, so
  `status` and `logs` failed. `refresh-firewall` updates the rule (not tested yet).
- Do not trust IP location data for the egress. The flight 2 address was in a block with the name
  `Intelsat_CA_France`, but Cloudflare served it from London.
- On flight 1, the onboard PEP answered every TCP handshake on board in about 5 ms. This includes closed
  ports and port 8444. The upstream statement "non-443 ports pass through untouched" was not true there.
- The round-trip time was 1.4 to 2.9 s on flight 1 (ICMP) and 680 ms on flight 2. The satmux PSK
  handshake took 1.4 to 1.6 s.
- On flight 1, the satellite jitter was larger than the latency differences between nearby Regions.
  On flight 2, the paired benchmark gave clear results. Egress in Europe: London, Frankfurt and Paris
  first, Asia 107 to 206 ms slower. Egress in Perth: Sydney first, Singapore and Tokyo 81 ms slower,
  London 172 ms slower.
- With a full-tunnel home VPN, all traffic went through the home network first. satmux carriers inside
  it would cross the ocean two times. `satmuxctl` sends the carriers through Wi-Fi in that case.
- Two `satmuxctl up` runs at the same time overwrote each other's SSH keys and PSK. Now `satmuxctl`
  holds a lock (`.state/.lock`) during each command that changes the session. A second command stops
  with an error.
- Flight 3 exited in Honolulu, then in Perth, then in Tokyo. Each move changed the best Region.
- After some use, a carrier became slow (about 1 Mbit/s), and new connections stayed fast. Carrier
  rotation (`--rotate-mb`, `--rotate-min`) keeps the carriers new.
- The GitHub API allows 60 requests per hour per IP without a token. All satmux modes share the relay
  IP, so long benchmarks got HTTP 403. `gh` with a login has a higher limit.

## How it works

```text
laptop                          satellite + onboard PEP          Lightsail relay (near the egress)
satmux client  ==== 12 TCP carriers to :8444 ==================>  satmux server (systemd) ---> internet
127.0.0.1:1080 SOCKS5, :8080 HTTP CONNECT, :8081 ground fetch
```

- **Terraform** (`terraform/`) creates the instance, its firewall rules, a session SSH key pair, and a
  cloud-side TTL schedule. All cloud resources come from Terraform.
- **Bootstrap** (`scripts/bootstrap.sh`) runs as Lightsail user data on the first boot. It installs
  the session SSH host key, the pinned upstream commit, BBR and the systemd unit. It contains no PSK.
- **PSK install** (`scripts/configure-server.sh`) runs over SSH. The PSK goes through stdin only.
- **Client** (`scripts/satmux-client.py`) starts the upstream client. On macOS, the client sends the
  carriers through the physical interface (for example, `en0`). Set `--bind-interface none` to follow
  the default route. The client replaces each idle carrier after 2 MB or 2 minutes
  (`--rotate-mb`, `--rotate-min`). On flight 3, carriers became slow after use. With rotation,
  slow downloads fell from 11 of 15 to 1 of 30.
- **`satmuxctl`** connects these steps. It uses Python 3.9+ and the standard library only.

## Requirements

- macOS (tested on macOS 26) with Python 3.9 or later, `git`, `curl`, `ssh` and `ssh-keygen`.
- Terraform 1.6 or later and the AWS CLI v2.
- AWS credentials in the standard chain. Set `AWS_PROFILE`, or give `--profile`. For SSO, run
  `aws sso login` first.
- IAM permissions for Lightsail, EventBridge Scheduler, IAM roles (`satmux-*-ttl`), STS, and
  `ec2:DescribeRegions` (to see which opt-in Regions are enabled).

## Start a session

```bash
./satmuxctl up                         # find the egress, benchmark nearby Regions, choose one
./satmuxctl up --country KH            # a country code or name
./satmuxctl up --region ap-southeast-2 # an explicit Region (no detection)
./satmuxctl up --bundle micro_3_0      # 1 GB RAM instead of 512 MB
./satmuxctl up --ttl 16h               # the cloud schedule deletes the relay after 16 hours
./satmuxctl up --port 443              # carriers on port 443, like web traffic (default 8444)
./satmuxctl up --system-proxy          # also change the macOS proxy settings (opt-in)
```

`up` does these steps:

1. Make sure that the AWS credentials work.
2. Find the Region (see [Region selection](#region-selection)).
3. Stop if a session exists. A session with no client running is resumed.
4. Make a session name, a 256-bit PSK, a client SSH key and an SSH host key in `.state/` (mode 0600).
5. Make sure that the bundle, blueprint and Availability Zone exist in the Region (Lightsail API).
6. Run `terraform init` and `terraform apply`.
7. Connect over SSH with the session host key and wait for the first-boot setup.
8. Install the PSK over SSH and start `satmux.service`. Show the BBR state.
9. Do the satmux handshake with the PSK, and make sure that a wrong PSK fails.
10. Start the local client and wait for the carriers.
11. Optional: run the upstream `bin/satmux-macos on`.
12. Show the connection data and the cost estimate.

## Use the relay

Per application (recommended):

```bash
eval "$(./satmuxctl env)"
curl https://api.ipify.org     # shows the relay IP
```

`satmuxctl env` prints these lines:

```bash
export ALL_PROXY=socks5h://127.0.0.1:1080
export HTTPS_PROXY=http://127.0.0.1:8080
export HTTP_PROXY=http://127.0.0.1:8080
```

For the whole system, run `./satmuxctl proxy on`. This runs the upstream `bin/satmux-macos on`. It changes:

- the Wi-Fi SOCKS, HTTP and HTTPS proxy settings,
- `http.proxy` in `~/.gitconfig`,
- the `gh` setting `http_unix_socket`,
- the `launchctl` variables `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` and `NO_PROXY`.

Run `./satmuxctl proxy off` to undo it. `down` also undoes it.

The system proxy and `satmuxctl env` exclude private IPv4 ranges and the relay IP.
Add each internal hostname with `--bypass` so macOS can route it through the VPN.
Repeat `--bypass` for more hosts. The session keeps the list when you turn the proxy off.

```bash
./satmuxctl proxy on --bypass internal.example.com
```

Ground fetch (one satellite round trip per request, TLS ends on the relay):

```bash
curl http://127.0.0.1:8081/https://example.com/
vendor/satmux/bin/satmux-get https://example.com/file.tar.gz   # parallel range download
```

## Dual relays

The internet exit of a flight can move: on flight 3, it moved three times. In dual mode, two relays run
at the same time, and a local front sends each new connection to the better route:

```text
apps --> front 127.0.0.1:1080 SOCKS5, :8080 HTTP, :8081 ground fetch
           |--> relay a (for example Sydney)   127.0.0.1:11080 / 18080 / 18081
           |--> relay b (for example Oregon)   127.0.0.1:21080 / 28080 / 28081
           '--> direct (SOCKS5 and HTTP only, when the relays are slower)
```

```bash
./satmuxctl dual up --region ap-southeast-2 --region us-west-2   # two new relays, then the front
./satmuxctl dual up --region us-west-2   # keep the current relay as relay a, add relay b
./satmuxctl dual status                  # routes, probe times, internet exit, events
./satmuxctl dual down                    # stop the front and delete both relays
```

Every 30 seconds, the watcher in the front does these checks:

- It measures a ground fetch and a SOCKS5 request through each relay, and a direct request.
- The faster relay becomes active when it wins by 60 ms in two checks in a row. The front stops using
  a relay at once when it fails two checks in a row.
- SOCKS5 and HTTP go direct when the active relay is slower than direct by 150 ms in two checks in a
  row, or when no relay works. They use the relay again when it is about as fast as direct. Ground
  fetch always uses a relay.
- The Cloudflare trace page names the internet exit (for example `NRT`). When it changes, the watcher
  compares the Regions again.
- Fallback: when a new Region beats both relays by 80 ms for 10 minutes, the watcher deletes the relay
  that is not in use and makes a new one in that Region. Use `--fallback-wait` to change the wait, or
  `--no-fallback` to stop rebuilds.

Choose the two Regions by the expected internet exits, not by the airports. On flight 3, Intelsat used
exits in Honolulu, Perth and Tokyo.

Each relay is a separate session: relay a uses `.state/`, and relay b uses `.state/slots/b/`. For
example, `./satmuxctl --slot b status` shows relay b. In dual mode, `proxy on` points the macOS proxy
at the front. Two relays cost about $0.013 per hour. After the exit IP changes, the SSH rule of each
relay allows only the old IP, so `status` and `logs` stop for that relay. The proxies continue.

## Other commands

| Command | What it does |
|---|---|
| `status` | Shows the session, client, carriers, instance state, TTL schedule and relay health. |
| `logs` | Shows `journalctl -u satmux` from the relay. Use `-f`, `--bootstrap` or `--client`. |
| `test` | Runs 13 checks: proxies, loopback listeners, PSK, wrong PSK, SSRF guard, BBR, file modes. |
| `benchmark` | Compares direct, SOCKS5, HTTP CONNECT and ground fetch. Saves `results/bench-*.json`. |
| `benchmark --upstream` | Runs the upstream `bin/satmux-bench`. |
| `benchmark --quick` | Loads 6 sites at the same time: direct, SOCKS5 and ground fetch, with bars. Good for screenshots. |
| `benchmark-regions` | Finds the egress and ranks Regions. Makes no cloud resources. |
| `client start/stop/restart/status` | Controls the local client only. |
| `refresh-firewall` | Finds your public IP again and updates the SSH rule. |
| `extend DURATION` | Adds time to the TTL, for example `extend 10h`. Terraform moves the delete schedule. The relay does not change. |
| `cleanup [--delete]` | Finds satmux resources in all Regions that no session owns. |
| `ssh` | Opens SSH to the relay with the session host key. |
| `resolve LOCATION` | Shows the Region for a location. No network. |
| `down` | Restores the proxy settings, stops the client, destroys the relay and removes the session files. |
| `dual up/status/down` | Two relays and a local front with a watcher and fallback. See [Dual relays](#dual-relays). |
| `plan` | Shows the Terraform plan of the session. Read-only. |
| `--slot NAME` | Runs a command for one relay of dual mode, for example `./satmuxctl --slot b status`. |

## Region selection

Order of priority:

1. `--region` (an AWS Region ID).
2. `--country`: an ISO 3166-1 alpha-2 code (`KH`), a country name (`Cambodia`), a geographic name
   (`US West`, `Southeast Asia`), or a Region ID. Case, hyphens and dashes have no effect.
3. Automatic: `ipinfo.io` gives the egress IP, country, coordinates and ASN. The country table
   gives a Region. The nearest Regions by distance are also candidates. A short benchmark can
   change the choice.

To add a location, edit `config/regions.json`. Run `python3 -m unittest discover -s tests`.

The egress of the satellite provider is more important than the position of the aircraft. On the
test flights, the egress was in Perth, Australia, and in Europe. Neither place was near the route,
and the egress changed during one flight.

The benchmark does not use TCP connect time. The onboard PEP on the first test flight answered every TCP
handshake on board in about 5 ms, also on closed ports. Instead, `satmuxctl` keeps one HTTPS
connection to `dynamodb.<region>.amazonaws.com` for each candidate. In each round, it sends one
`/ping` request to all candidates at the same time. The difference to the fastest Region in the
same round removes most of the satellite jitter. A Region must be faster than the geographic choice
by more than 40 ms, or the geographic choice stays. These endpoints are only an estimate of the
path to a Lightsail instance.

`satmuxctl` gets the Lightsail Regions, bundles, blueprints and zones from the API. Some opt-in
Regions (`ap-east-1`, `ap-southeast-3`, `ap-southeast-5`, `eu-south-2`) must be enabled in the account.
Sydney and Mumbai use other bundle IDs for the same size: `nano_3_0` becomes `nano_3_2`.

On a long flight, the egress can move. On flight 2 it moved from Europe to Australia. Run
`./satmuxctl benchmark-regions` from time to time, and when the connection gets slower. If its choice
is not the Region of the relay, run `./satmuxctl down`, then `./satmuxctl up`. To keep the same relay
for longer, run `./satmuxctl extend 6h`.

## Security

### What is protected

- **PSK.** `up` makes a new 256-bit PSK for each session (`secrets.token_hex(32)`). It is in
  `.state/psk` (0600) and in `/etc/satmux/server.env` (root, 0600). It goes to the relay through SSH
  stdin. It is not in Terraform variables, Terraform state, user data or the process arguments.
- **SSH host identity.** Lightsail does not publish host keys until someone uses its browser SSH
  client (`hostKeys` was empty). So `up` makes an ed25519 host key for each session and sends it in
  user data, through the authenticated AWS API. Bootstrap installs it first. `ssh` then uses
  `StrictHostKeyChecking=yes` with a session `known_hosts` file. There is no trust on first use, and
  your `~/.ssh/known_hosts` does not change. The cost: the host private key is in user data and in
  the local Terraform state. A person who can read either one already controls the account or the laptop.
- **Firewall.** The Lightsail default rules (22 and 80 open to all) are replaced. TCP 22 is open only
  to your detected public IPs (/32). The satmux port is open to `0.0.0.0/0` by default, because inflight
  egress IPs can change. Use `--allowed-cidr` to limit it. The instance has no IPv6 address
  (`ip_address_type = "ipv4"`), so no IPv6 rules are necessary. There is no HTTP or HTTPS listener.
- **Local listeners.** The upstream client listens on 127.0.0.1 only. `satmuxctl test` checks this.
- **Relay service.** systemd runs satmux as the `satmux` system user with `ProtectSystem=strict`,
  `NoNewPrivileges`, no capabilities and `MemoryMax=384M`. `IPAddressDeny` blocks the instance metadata
  service and the relay's own localhost (only the DNS stub 127.0.0.53 is allowed). An authenticated
  stream cannot reach them. `satmuxctl test` checks this.
- **Lightsail access.** A person with Lightsail permissions in the account can open SSH through the
  Lightsail console and read the PSK.

### Limits of the upstream protocol (commit `2922ebb`)

I read `satmux.py` before this POC. Important points:

1. **The handshake has authentication, the carrier stream does not.** The client and the relay
   prove the PSK with HMAC-SHA256 over a fresh 32-byte server nonce. After that, frames have no MAC.
2. **SOCKS5 and HTTP CONNECT data is not encrypted by satmux.** `FT_OPEN` frames send the destination
   host and port in clear text. Data frames are raw or zlib only. For HTTPS, TLS from your laptop to the
   site protects the content. Plain `http://` traffic is readable and changeable on the path, as it
   is without satmux.
3. **Ground fetch encryption is not authenticated.** It XORs zlib data with a BLAKE2b keystream for each
   carrier. There is no MAC. A person on the path who knows or guesses the plaintext can change a
   response or make a new one. The relay ends TLS for ground fetch, so your laptop cannot detect it.
4. **No replay protection in a carrier.** The receiver does not check the sequence number. A person on
   the path can send an `FT_FETCH` frame again, which repeats the request (for example a POST).
5. **Takeover of a carrier.** A person who can inject packets into a carrier TCP connection (for
   example a PEP) can open streams through your relay. Your relay is then an open proxy for that person.
6. **No limit on decompression.** One injected frame can decompress to about 64 MB. `MemoryMax`
   restarts satmux before the relay runs out of memory.

Rules for use:

- Send sensitive traffic through SOCKS5 or HTTP CONNECT only, to HTTPS sites. TLS stays end to end.
- Do not send passwords, cookies or tokens through ground fetch (port 8081). Do not send POST requests through it.
- Do not use satmux in place of an audited VPN.
- satmux does not go around captive portals or paid Wi-Fi. Log in to the cabin Wi-Fi first.

## Lifecycle and recovery

`down` does these steps in sequence:

1. Run `satmux-macos off` if the session enabled the system proxy.
2. Stop the local client (SIGTERM, then SIGKILL) and remove `/tmp/satmux-gh-tls.sock`.
3. Run `terraform destroy` (three attempts).
4. Make sure that the Lightsail API no longer knows the instance.
5. Remove the PSK, the SSH keys, the Terraform state and the logs. A one-line summary stays in
   `.state/history.jsonl`.

If a step fails, `down` keeps all session files. Run `down` again when the cause is fixed.

Protection against orphaned instances:

- There is one session at a time. `up` refuses a new Region or size while a session exists.
- A lock (`.state/.lock`) lets only one command change the session at a time.
- `session.json` is written before `terraform apply` starts. A stopped `up` is visible to `status` and `down`.
- A `terraform_data` resource records the Region and the session name of the first apply. A
  precondition stops a plan with another Region or name. Terraform therefore cannot lose the old
  instance from the state.
- Ctrl-C during `up` lets Terraform stop correctly and save the state.
- `cleanup` finds satmux instances, key pairs, schedules and roles in all Regions.

### Cloud-side TTL

A stopped Lightsail instance still costs money, and a tag does nothing. So the relay deletes itself.
An EventBridge Scheduler one-time schedule calls `lightsail:DeleteInstance` at `created_at + ttl`.
It uses a universal target, so no Lambda is necessary. The IAM role can delete only an instance in
the Region with the tag `Session=<session name>`. Its trust policy requires this account and the
`default` schedule group. This works when the laptop is off.

Terraform creates the schedule before the instance and destroys it after the instance. If a destroy
stops halfway, the schedule is still there. The first version used the instance ARN in the policy,
so a destroy deleted the schedule first. On the test flight, the cabin Wi-Fi stopped during that
destroy, and for some minutes nothing could delete the instance.

Notes from the first apply:

- The schedule input uses the API member names in PascalCase: `{"InstanceName": "..."}`.
- In the trust policy, `aws:SourceArn` must be the schedule group ARN, not the schedule ARN.
- `lightsail:DeleteInstance` supports the `aws:ResourceTag/${TagKey}` condition key.

After the schedule runs, the key pair, the role and the completed schedule stay. They cost nothing.
`down` removes them and updates the state.

### Recovery

| Problem | Action |
|---|---|
| `up` stopped or failed | Run `./satmuxctl up` again to continue, or `./satmuxctl down`. |
| SSH fails after your IP changed | Run `./satmuxctl refresh-firewall`. |
| No carriers, or the VPN changed | Run `./satmuxctl client restart --bind-interface auto`. |
| The session expired | Run `./satmuxctl down`, then `./satmuxctl up`. |
| The flight is longer than the TTL | Run `./satmuxctl extend 6h` before the TTL ends. |
| `down` fails | Fix the network or the credentials, then run `./satmuxctl down` again. |
| You lost `.state/` | Run `./satmuxctl cleanup`, then `./satmuxctl cleanup --delete`. |
| The browser does not work after a test | Run `./satmuxctl proxy off`, or `vendor/satmux/bin/satmux-macos off`. |

## Costs

Data from the AWS Lightsail FAQ and the data transfer page, checked on 2026-12-03:

- Compute is billed by the hour, up to the monthly price. The rate is about the monthly price
  divided by 744. The $5 plan costs about $0.0067 per hour, so a 12-hour session costs about $0.08.
- A stopped instance still costs money.
- The $5 plan (512 MB) has 1 TB of transfer per month. Sydney, Mumbai, Jakarta, Malaysia, Hong Kong and
  São Paulo have half.
- IN and OUT both use the allowance. Only OUT above the allowance costs money. The rates are in
  `config/pricing.json`: $0.09/GB in the US and Europe, $0.12 in Singapore, $0.17 in Sydney.
- The allowance is shared by all instances of the same bundle in a Region for the month. A new instance
  does not reset it.
- AWS does not say if a session of a few hours gets the full allowance or a part of it.

A relay receives each byte (IN) and sends it again (OUT). A 25 GB download therefore uses about 50 GB
of the allowance. `up` shows two values for the transfer cost:

- Best case: the full monthly allowance is available. 25 GB costs $0 in all Regions.
- Worst case: the allowance is prorated by hours. 12 hours in Sydney gives 8.3 GB. Then about 21 GB of
  OUT costs $0.17/GB, about $3.50.

The POC makes no static IP, no snapshots, no extra disk, no load balancer and no DNS records.

## Tests

```bash
python3 -m unittest discover -s tests -v    # offline: locations, bundles, costs, handshake
terraform -chdir=terraform fmt -check -recursive
terraform -chdir=terraform validate
./satmuxctl test                            # live relay: 13 checks
./satmuxctl benchmark                       # direct vs SOCKS5 vs CONNECT vs ground fetch
./satmuxctl benchmark --quick --repeat 5    # 6 sites at once; stop other network users first
./satmuxctl status                          # includes `ss` carrier and BBR counts from the relay
```

On the relay: `systemctl status satmux`, `journalctl -u satmux --no-pager`, `ss -lntp`, and
`sysctl net.ipv4.tcp_congestion_control net.core.default_qdisc net.ipv4.tcp_available_congestion_control`.

To simulate a GEO link (about 620 ms, 1% loss, 5 Mbit/s), use `tc netem` on an isolated Linux test
machine. Do not use it on the relay or on your laptop. The POC does not include this test.

## Files

```text
satmuxctl                  CLI (Python standard library)
config/regions.json        location to Region map and Region coordinates
config/pricing.json        transfer prices per Region, with sources
scripts/bootstrap.sh       first boot (user data): host key, packages, user, checkout, BBR, unit
scripts/configure-server.sh  PSK install over SSH, start, readiness report
scripts/satmux-client.py   upstream client, with carriers optionally on one interface
systemd/satmux.service     relay unit with hardening
terraform/                 instance, firewall, key pair, TTL schedule and role (local state)
tests/test_regions.py      offline unit tests
docs/benchmarks.md         benchmark results from flights
docs/img/                  benchmark screenshots
.state/                    session files (not in Git): PSK, keys, state, logs; slots/ and front/ in dual mode
vendor/satmux/             upstream checkout at the pinned commit (not in Git)
```

## Follow-ups

- Do the ground test in [Status](#status). Add the results of each new flight to [Benchmarks](docs/benchmarks.md).
- Add a large-download test with parallel streams (upstream `bin/satmux-get`) to `satmuxctl benchmark`.
- See a fallback rebuild from start to end in dual mode. Add a timestamp to each carrier rotation in the log.
- Suggest the Region pair for `dual up` from the history of exits for each provider.
- Add the private IPv4 ranges (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`) to `IPAddressDeny` in the
  unit. Now an authenticated stream can open private addresses, for example other Lightsail instances
  in the Region.
- Make `proxy off` restore the earlier proxy bypass list. The upstream `satmux-macos off` sets it to `*.local, 169.254/16`.
- Add IPv6 (`dualstack`) with explicit IPv6 rules.
- Use a schedule group for each session, so that the role trust is limited to one schedule.
- Ask upstream for an AEAD carrier (for example ChaCha20-Poly1305 over each frame) with replay
  protection, or run satmux inside WireGuard or TLS.

## Credits

- [satmux](https://github.com/Th0rgal/satmux) is by Thomas Marchand ([Th0rgal](https://github.com/Th0rgal)),
  with the MIT license. satmux keeps the warm carrier connections, opens streams in 0 RTT and does the ground fetch.
- This repository does not contain the satmux code. `satmuxctl` clones satmux at a pinned commit and
  runs it without changes on the relay and on the laptop.
- `satmuxctl test` and the unit tests have their own small implementation of the satmux carrier
  handshake, to check the relay.
- The inflight measurements in the satmux README were the start point for this project.

## License

MIT. See [LICENSE](LICENSE). satmux has its own MIT license.
