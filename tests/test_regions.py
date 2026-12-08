"""Offline unit tests for satmuxctl: location mapping, bundle/blueprint choice, durations, cost.

Run: python3 -m unittest discover -s tests -v
"""
import importlib.machinery
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_loader = importlib.machinery.SourceFileLoader("satmuxctl", str(ROOT / "satmuxctl"))
_spec = importlib.util.spec_from_loader("satmuxctl", _loader)
smc = importlib.util.module_from_spec(_spec)
_loader.exec_module(smc)

CFG = json.loads((ROOT / "config" / "regions.json").read_text())
PRICING = json.loads((ROOT / "config" / "pricing.json").read_text())


class SpecTable(unittest.TestCase):
    """The mapping table from the POC spec."""

    TABLE = {
        "Australia": "ap-southeast-2", "New Zealand": "ap-southeast-2", "Cambodia": "ap-southeast-1",
        "Singapore": "ap-southeast-1", "Thailand": "ap-southeast-1", "Vietnam": "ap-southeast-1",
        "Philippines": "ap-southeast-1", "Malaysia": "ap-southeast-5", "Indonesia": "ap-southeast-3",
        "Japan": "ap-northeast-1", "South Korea": "ap-northeast-2", "Hong Kong": "ap-east-1",
        "Taiwan": "ap-northeast-1", "India": "ap-south-1", "United Kingdom": "eu-west-2",
        "Netherlands": "eu-central-1", "Germany": "eu-central-1", "France": "eu-west-3",
        "Ireland": "eu-west-1", "United States – West": "us-west-2",
        "United States – Central": "us-east-2", "United States – East": "us-east-1",
        "Canada": "ca-central-1", "Brazil": "sa-east-1",
    }

    def test_every_spec_row(self):
        for location, region in self.TABLE.items():
            with self.subTest(location=location):
                self.assertEqual(smc.resolve_location(location, CFG).region, region)

    def test_every_mapped_region_has_coordinates(self):
        for code, c in CFG["countries"].items():
            regions = [c["region"], *c.get("subregions", {}).values()]
            for r in regions:
                self.assertIn(r, CFG["regions"], f"{code} -> {r} has no coordinates")


class Resolve(unittest.TestCase):
    def test_iso_codes_any_case(self):
        self.assertEqual(smc.resolve_location("KH", CFG).region, "ap-southeast-1")
        self.assertEqual(smc.resolve_location("kh", CFG).region, "ap-southeast-1")
        self.assertEqual(smc.resolve_location("au", CFG).country, "AU")

    def test_names_and_aliases(self):
        self.assertEqual(smc.resolve_location("cambodia", CFG).region, "ap-southeast-1")
        self.assertEqual(smc.resolve_location("  New   Zealand ", CFG).region, "ap-southeast-2")
        self.assertEqual(smc.resolve_location("UK", CFG).region, "eu-west-2")
        self.assertEqual(smc.resolve_location("Great Britain", CFG).region, "eu-west-2")
        self.assertEqual(smc.resolve_location("Viet Nam", CFG).region, "ap-southeast-1")
        self.assertEqual(smc.resolve_location("Republic of Korea", CFG).region, "ap-northeast-2")

    def test_us_variants(self):
        self.assertEqual(smc.resolve_location("US", CFG).region, "us-east-2")
        self.assertEqual(smc.resolve_location("United States", CFG).region, "us-east-2")
        for text in ("US-West", "us west", "United States - West", "United States — West", "usa_west"):
            with self.subTest(text=text):
                self.assertEqual(smc.resolve_location(text, CFG).region, "us-west-2")

    def test_explicit_region_ids_pass_through(self):
        for rid in ("ap-southeast-2", "eu-central-1", "us-gov-west-1", "AP-SOUTHEAST-1"):
            with self.subTest(rid=rid):
                self.assertEqual(smc.resolve_location(rid, CFG).region, rid.lower())

    def test_geographic_names(self):
        self.assertEqual(smc.resolve_location("Southeast Asia", CFG).region, "ap-southeast-1")
        self.assertEqual(smc.resolve_location("Europe", CFG).region, "eu-central-1")

    def test_unknown(self):
        for text in ("Atlantis", "", "XX", "in the air"):
            with self.subTest(text=text), self.assertRaises(LookupError):
                smc.resolve_location(text, CFG)

    def test_two_letter_code_is_not_confused_with_alias(self):
        # 'IN' is India, 'ID' is Indonesia.
        self.assertEqual(smc.resolve_location("IN", CFG).region, "ap-south-1")
        self.assertEqual(smc.resolve_location("id", CFG).region, "ap-southeast-3")


class Geography(unittest.TestCase):
    def test_nearest_regions_from_perth(self):
        # The inflight egress seen on 2026-12-03 (Intelsat, geolocated to Perth).
        near = [r for r, _ in smc.nearest_regions(-31.95, 115.86, CFG, None, 3)]
        self.assertEqual(near[0], "ap-southeast-3")  # Jakarta is closest on a great circle
        self.assertIn("ap-southeast-2", near)
        self.assertIn("ap-southeast-1", near)

    def test_allowed_filter(self):
        near = smc.nearest_regions(-31.95, 115.86, CFG, {"ap-southeast-2", "eu-west-1"}, 4)
        self.assertEqual([r for r, _ in near], ["ap-southeast-2", "eu-west-1"])

    def test_geo_region_us_subregion_by_coordinates(self):
        self.assertEqual(smc.geo_region_for("US", 47.61, -122.33, CFG), "us-west-2")  # Seattle
        self.assertEqual(smc.geo_region_for("US", 40.71, -74.0, CFG), "us-east-1")  # New York
        self.assertEqual(smc.geo_region_for("US", 41.88, -87.63, CFG), "us-east-2")  # Chicago
        self.assertEqual(smc.geo_region_for("US", None, None, CFG), "us-east-2")
        self.assertEqual(smc.geo_region_for("AU", -31.95, 115.86, CFG), "ap-southeast-2")
        self.assertIsNone(smc.geo_region_for("ZZ", 0, 0, CFG))

    def test_km(self):
        self.assertAlmostEqual(smc.km(0, 0, 0, 1), 111.19, places=1)
        self.assertEqual(smc.km(10, 10, 10, 10), 0)


class Choose(unittest.TestCase):
    @staticmethod
    def probe(rel, n=6, mn=900.0):
        return {"n": n, "rel_median_ms": rel, "min_ms": mn, "median_ms": mn + rel}

    def test_geo_kept_within_margin(self):
        probes = {"ap-southeast-2": self.probe(30), "ap-southeast-1": self.probe(0)}
        region, reason = smc.choose_region("ap-southeast-2", probes, 40)
        self.assertEqual(region, "ap-southeast-2")
        self.assertIn("geographic", reason)

    def test_faster_region_wins_beyond_margin(self):
        probes = {"ap-southeast-2": self.probe(120), "ap-southeast-1": self.probe(0)}
        self.assertEqual(smc.choose_region("ap-southeast-2", probes, 40)[0], "ap-southeast-1")

    def test_benchmark_failure_falls_back_to_geo(self):
        probes = {"ap-southeast-2": {"n": 0}, "ap-southeast-1": {"n": 1, "rel_median_ms": 0, "min_ms": 1}}
        region, reason = smc.choose_region("ap-southeast-2", probes, 40)
        self.assertEqual(region, "ap-southeast-2")
        self.assertIn("failed", reason)


class Bundles(unittest.TestCase):
    # Shapes from 'aws lightsail get-bundles' on 2026-12-03.
    SYDNEY = [
        {"bundleId": "nano_3_2", "isActive": True, "price": 5.0, "transferPerMonthInGb": 512,
         "supportedPlatforms": ["LINUX_UNIX"], "publicIpv4AddressCount": 1},
        {"bundleId": "micro_3_2", "isActive": True, "price": 7.0, "transferPerMonthInGb": 1024,
         "supportedPlatforms": ["LINUX_UNIX"], "publicIpv4AddressCount": 1},
        {"bundleId": "nano_ipv6_3_2", "isActive": True, "price": 3.5, "transferPerMonthInGb": 512,
         "supportedPlatforms": ["LINUX_UNIX"], "publicIpv4AddressCount": 0},
        {"bundleId": "nano_2_2", "isActive": False, "price": 5.0, "transferPerMonthInGb": 512,
         "supportedPlatforms": ["LINUX_UNIX"], "publicIpv4AddressCount": 1},
    ]
    SINGAPORE = [
        {"bundleId": "nano_3_0", "isActive": True, "price": 5.0, "transferPerMonthInGb": 1024,
         "supportedPlatforms": ["LINUX_UNIX"], "publicIpv4AddressCount": 1},
        {"bundleId": "micro_3_0", "isActive": True, "price": 7.0, "transferPerMonthInGb": 2048,
         "supportedPlatforms": ["LINUX_UNIX"], "publicIpv4AddressCount": 1},
    ]

    def test_exact_id(self):
        self.assertEqual(smc.pick_bundle("nano_3_0", self.SINGAPORE)["bundleId"], "nano_3_0")

    def test_regional_equivalent(self):
        self.assertEqual(smc.pick_bundle("nano_3_0", self.SYDNEY)["bundleId"], "nano_3_2")
        self.assertEqual(smc.pick_bundle("micro_3_0", self.SYDNEY)["bundleId"], "micro_3_2")

    def test_ipv6_only_and_inactive_are_not_chosen(self):
        self.assertNotEqual(smc.pick_bundle("nano_3_0", self.SYDNEY)["bundleId"], "nano_ipv6_3_2")
        with self.assertRaises(LookupError):
            smc.pick_bundle("nano_2_0", self.SYDNEY)

    def test_unknown_bundle(self):
        with self.assertRaises(LookupError):
            smc.pick_bundle("large_3_0", self.SINGAPORE)

    def test_blueprint(self):
        bps = [
            {"blueprintId": "ubuntu_22_04", "isActive": True, "version": "22.04 LTS", "platform": "LINUX_UNIX"},
            {"blueprintId": "ubuntu_24_04", "isActive": True, "version": "24.04 LTS", "platform": "LINUX_UNIX"},
            {"blueprintId": "ubuntu_26_04", "isActive": False, "version": "26.04 LTS", "platform": "LINUX_UNIX"},
            {"blueprintId": "debian_12", "isActive": True, "version": "12", "platform": "LINUX_UNIX"},
        ]
        self.assertEqual(smc.pick_blueprint(None, bps), "ubuntu_24_04")
        self.assertEqual(smc.pick_blueprint("debian_12", bps), "debian_12")
        with self.assertRaises(LookupError):
            smc.pick_blueprint("ubuntu_26_04", bps)


class Durations(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(smc.parse_duration_hours("16h"), 16)
        self.assertEqual(smc.parse_duration_hours("90m"), 1.5)
        self.assertEqual(smc.parse_duration_hours("1h30m"), 1.5)
        self.assertEqual(smc.parse_duration_hours("12"), 12)
        self.assertEqual(smc.parse_duration_hours("0.5h"), 0.5)

    def test_reject(self):
        for bad in ("", "abc", "0h", "200h", "-1h", "5d"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                smc.parse_duration_hours(bad)


class Cost(unittest.TestCase):
    def test_sydney_nano_12h_25gb(self):
        e = smc.estimate_cost({"price": 5.0, "transferPerMonthInGb": 512}, "ap-southeast-2", 12, 25, PRICING)
        self.assertAlmostEqual(e["hourly_usd"], 5.0 / 744)
        self.assertAlmostEqual(e["compute_usd"], 12 * 5.0 / 744)  # about $0.08
        self.assertEqual(e["counted_gb"], 50)
        self.assertEqual(e["transfer_best_usd"], 0.0)  # 50 GB fits in 512 GB
        prorated = 512 * 12 / 744
        self.assertAlmostEqual(e["transfer_worst_usd"], (25 - prorated / 2) * 0.17)

    def test_compute_capped_at_monthly(self):
        e = smc.estimate_cost({"price": 5.0, "transferPerMonthInGb": 1024}, "us-west-2", 2000, 0, PRICING)
        self.assertEqual(e["compute_usd"], 5.0)

    def test_unknown_rate(self):
        e = smc.estimate_cost({"price": 5.0, "transferPerMonthInGb": 1024}, "eu-south-2", 12, 25, PRICING)
        self.assertIsNone(e["transfer_best_usd"])


class Handshake(unittest.TestCase):
    """satmux_handshake against an in-process copy of the upstream server handshake."""

    def setUp(self):
        import hashlib
        import hmac
        import os
        import socket
        import threading

        self.psk = os.urandom(32)
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(4)
        self.port = self.srv.getsockname()[1]

        def serve():
            while True:
                try:
                    c, _ = self.srv.accept()
                except OSError:
                    return
                with c:
                    nonce = os.urandom(32)
                    c.sendall(nonce)
                    hello = smc._recv_exact(c, 48)
                    sid, mac = hello[:16], hello[16:]
                    exp = hmac.new(self.psk, b"ORB-MUX-V3" + nonce + sid, hashlib.sha256).digest()
                    if len(hello) == 48 and hmac.compare_digest(mac, exp):
                        c.sendall(hmac.new(self.psk, b"ORB-MUX-V3-OK" + nonce + sid, hashlib.sha256).digest())

        threading.Thread(target=serve, daemon=True).start()

    def tearDown(self):
        self.srv.close()

    def test_right_and_wrong_psk(self):
        self.assertEqual(smc.satmux_handshake("127.0.0.1", self.port, self.psk, timeout=5)[0], "ok")
        self.assertEqual(smc.satmux_handshake("127.0.0.1", self.port, b"\x00" * 32, timeout=5)[0], "rejected")

    def test_closed_port(self):
        self.srv.close()
        self.assertEqual(smc.satmux_handshake("127.0.0.1", self.port, self.psk, timeout=3)[0], "unreachable")


class PingParsing(unittest.TestCase):
    def test_macos_and_linux(self):
        mac = "round-trip min/avg/max/stddev = 679.269/681.490/685.728/2.998 ms"
        linux = "rtt min/avg/max/mdev = 10.123/11.456/12.789/0.500 ms"
        self.assertAlmostEqual(smc.parse_ping_avg(mac), 681.49)
        self.assertAlmostEqual(smc.parse_ping_avg(linux), 11.456)
        self.assertIsNone(smc.parse_ping_avg("100% packet loss"))


class Dual(unittest.TestCase):
    @staticmethod
    def step(sel, **probes):
        for key, ms in probes.items():
            sel.add(key.replace("_", ":"), ms)
        return sel.decide(("a", "b"))

    def test_slot_dir_and_names(self):
        self.assertEqual(smc.slot_dir("a"), smc.STATE_ROOT)
        self.assertEqual(smc.slot_dir("b"), smc.STATE_ROOT / "slots" / "b")
        self.assertTrue(smc.SLOT_RE.match("b"))
        self.assertFalse(smc.SLOT_RE.match("../x"))

    def test_parse_colo(self):
        self.assertEqual(smc.parse_colo("fl=29f\nh=www.cloudflare.com\ncolo=PER\nhttp=http/1.1\n"), "PER")
        self.assertIsNone(smc.parse_colo("no trace here"))

    def test_relay_switch_needs_two_checks(self):
        sel = smc.Selector(margin_ms=60, direct_margin_ms=150, window=1)
        common = dict(socks_a=1500, socks_b=1500, direct=1500)
        ev = self.step(sel, gate_a=700, gate_b=900, **common)
        self.assertEqual(sel.active, "a")
        self.assertIn("first choice", ev[0])
        self.step(sel, gate_a=700, gate_b=600, **common)
        self.assertEqual(sel.active, "a")  # one win is not enough
        ev = self.step(sel, gate_a=700, gate_b=600, **common)
        self.assertEqual(sel.active, "b")
        self.assertIn("100 ms faster", ev[0])

    def test_failing_relay_is_dropped_at_once(self):
        sel = smc.Selector()
        self.step(sel, gate_a=700, gate_b=900, socks_a=1500, socks_b=1500, direct=1500)
        self.step(sel, gate_a=None, gate_b=900, socks_a=None, socks_b=1500, direct=1500)
        self.assertEqual(sel.active, "a")  # one failure is not enough
        ev = self.step(sel, gate_a=None, gate_b=900, socks_a=None, socks_b=1500, direct=1500)
        self.assertEqual(sel.active, "b")
        self.assertIn("fails", ev[0])

    def test_direct_when_the_relay_is_slower(self):
        sel = smc.Selector(margin_ms=60, direct_margin_ms=150, window=1)
        self.step(sel, gate_a=700, gate_b=None, socks_a=1500, direct=1500)
        self.assertFalse(sel.direct)
        self.step(sel, gate_a=700, socks_a=1800, direct=1500)
        self.assertFalse(sel.direct)  # 300 ms slower once
        ev = self.step(sel, gate_a=700, socks_a=1800, direct=1500)
        self.assertTrue(sel.direct)
        self.assertIn("go direct", ev[0])
        self.step(sel, gate_a=700, socks_a=1510, direct=1500)
        ev = self.step(sel, gate_a=700, socks_a=1510, direct=1500)
        self.assertFalse(sel.direct)
        self.assertIn("again", ev[0])

    def test_no_relay_means_direct(self):
        sel = smc.Selector(window=1)
        self.step(sel, gate_a=None, gate_b=None, direct=1500)
        self.assertTrue(sel.direct)
        self.assertIsNone(sel.active)


class StateParsing(unittest.TestCase):
    def test_state_resources(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            old = smc.STATE_DIR
            smc.STATE_DIR = Path(d)
            try:
                self.assertEqual(smc.state_resources(), [])
                (Path(d) / "terraform.tfstate").write_text(json.dumps({"resources": [
                    {"mode": "data", "type": "aws_partition", "name": "current", "instances": [{}]},
                    {"mode": "managed", "type": "aws_lightsail_instance", "name": "this", "instances": [{}]},
                    {"mode": "managed", "type": "aws_iam_role", "name": "ttl", "instances": [{"index_key": 0}]},
                ]}))
                self.assertEqual(smc.state_resources(), ["aws_lightsail_instance.this", "aws_iam_role.ttl[0]"])
            finally:
                smc.STATE_DIR = old


if __name__ == "__main__":
    unittest.main()
