import datetime as dt
import json
import pathlib
import shutil
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "probe"))
import build  # noqa: E402
import probe  # noqa: E402


def rec(day, ok, protocol="vless-reality", operator="mts", **extra):
    base = {"ts": f"{day}T10:00:00+03:00", "protocol": protocol, "operator": operator,
            "network": "mobile", "region": "RU-MOW", "ok": ok, "source": "probe"}
    base.update(extra)
    return base


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        (self.root / "data" / "checks").mkdir(parents=True)
        shutil.copy(ROOT / "data" / "dict.json", self.root / "data" / "dict.json")
        (self.root / "README.md").write_text(f"x\n{build.START}\n{build.END}\ny\n", encoding="utf-8")
        self.addCleanup(shutil.rmtree, self.root)

    def write(self, day, records):
        path = self.root / "data" / "checks" / f"{day}.jsonl"
        path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    def run_build(self, *extra):
        return build.main(["--root", str(self.root), "--today", "2026-12-18", *extra])

    def test_classify(self):
        self.assertEqual(build.classify(2, 2), "nodata")
        self.assertEqual(build.classify(8, 10), "ok")
        self.assertEqual(build.classify(5, 10), "degraded")
        self.assertEqual(build.classify(2, 10), "degraded")
        self.assertEqual(build.classify(1, 10), "blocked")

    def test_empty_data(self):
        self.assertEqual(self.run_build(), 0)
        self.assertIn("Измерений за последние", (self.root / "README.md").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((self.root / "site" / "status.json").read_text())["cells"], [])

    def test_table_and_window(self):
        self.write("2026-12-14", [rec("2026-12-14", False)] * 5)          # outside the window
        self.write("2026-12-17", [rec("2026-12-17", True)] * 2)
        self.write("2026-12-18", [rec("2026-12-18", True), rec("2026-12-18", False),
                                  rec("2026-12-18", False, protocol="wireguard"),
                                  rec("2026-12-18", False, protocol="wireguard"),
                                  rec("2026-12-18", False, protocol="wireguard")])
        self.assertEqual(self.run_build(), 0)
        readme = (self.root / "README.md").read_text(encoding="utf-8")
        self.assertIn("| VLESS + Reality | 🟡 с перебоями (3/4) |", readme)
        self.assertIn("| WireGuard | 🔴 не работает (0/3) |", readme)
        self.assertTrue(readme.startswith("x\n") and readme.endswith("y\n"))
        self.assertTrue((self.root / "site" / "protocol" / "wireguard" / "index.html").exists())
        self.assertTrue((self.root / "site" / "operator" / "mts" / "index.html").exists())
        self.assertIn("WireGuard, МТС: не работает", (self.root / "site" / "llms.txt").read_text(encoding="utf-8"))

    def test_bad_records_fail(self):
        self.write("2026-12-18", [rec("2026-12-18", True, protocol="nope"),
                                  rec("2026-12-18", "yes"),
                                  {"ts": "2026-12-18T10:00:00", "protocol": "trojan", "operator": "mts",
                                   "network": "mobile", "region": "Moscow", "ok": True, "source": "probe"}])
        self.assertEqual(self.run_build("--check"), 1)

    def test_repo_data_is_valid(self):
        self.assertEqual(build.main(["--root", str(ROOT), "--check"]), 0)


class ProbeTest(unittest.TestCase):
    def test_config(self):
        ep = json.loads((ROOT / "probe" / "endpoints.example.json").read_text())[0]
        cfg = probe.singbox_config(ep, 1234)
        self.assertEqual(cfg["route"]["final"], "probe")
        self.assertEqual(cfg["inbounds"][0]["listen_port"], 1234)
        self.assertEqual(cfg["outbounds"][0]["type"], "vless")

    def test_record_passes_validation(self):
        class Args:
            operator, network, region, probe_id = "mts", "mobile", "RU-MOW", "p1"
        now = dt.datetime(2026, 12, 18, 10, 0, tzinfo=probe.MSK)
        r = probe.make_record("vless-reality", True, 300, Args, now)
        self.assertEqual(build.validate(r, build.load_dict(ROOT)), [])


if __name__ == "__main__":
    unittest.main()
