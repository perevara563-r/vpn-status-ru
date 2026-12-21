#!/usr/bin/env python3
"""Probe: run from a network inside Russia, write one record per protocol.

For each endpoint it starts sing-box with that single outbound, requests a test URL
through it and records whether the request succeeded.

Usage:
  python3 probe/probe.py --endpoints endpoints.json --operator mts --network mobile \
      --region RU-MOW --out data/checks

endpoints.json is private and is never committed. See endpoints.example.json.
"""
import argparse
import datetime as dt
import json
import pathlib
import subprocess
import tempfile
import time
import urllib.request

MSK = dt.timezone(dt.timedelta(hours=3))
TEST_URL = "http://cp.cloudflare.com/generate_204"   # fetched through the tunnel
CONTROL_URL = "https://ya.ru/"                        # fetched directly: is the network up at all
PORT = 20800
ATTEMPTS = 3
TIMEOUT = 10


def fetch(url, proxy=None, timeout=TIMEOUT):
    """Return (ok, milliseconds)."""
    handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy} if proxy else {})
    opener = urllib.request.build_opener(handler)
    started = time.monotonic()
    try:
        with opener.open(url, timeout=timeout) as resp:
            ok = 200 <= resp.status < 400
    except Exception:
        ok = False
    return ok, int((time.monotonic() - started) * 1000)


def singbox_config(endpoint, port=PORT):
    """Full sing-box config for one endpoint: local proxy in, the endpoint's tag out."""
    cfg = {
        "log": {"level": "error"},
        "inbounds": [{"type": "mixed", "tag": "in", "listen": "127.0.0.1", "listen_port": port}],
        "outbounds": list(endpoint.get("outbounds", [])),
        "route": {"final": endpoint["tag"]},
    }
    if endpoint.get("endpoints"):
        cfg["endpoints"] = list(endpoint["endpoints"])
    return cfg


def probe_endpoint(endpoint, singbox="sing-box", port=PORT):
    """Return (ok, latency_ms or None). ok is True if any attempt went through."""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(singbox_config(endpoint, port), f)
        path = f.name
    proc = subprocess.Popen([singbox, "run", "-c", path],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(2)
        if proc.poll() is not None:
            raise RuntimeError(f"sing-box exited for {endpoint['protocol']}: check the config")
        for _ in range(ATTEMPTS):
            ok, ms = fetch(TEST_URL, proxy=f"http://127.0.0.1:{port}")
            if ok:
                return True, ms
        return False, None
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        pathlib.Path(path).unlink(missing_ok=True)


def make_record(protocol, ok, latency_ms, args, now):
    rec = {"ts": now.isoformat(timespec="seconds"), "protocol": protocol,
           "operator": args.operator, "network": args.network, "region": args.region,
           "ok": ok, "source": "probe", "probe_id": args.probe_id}
    if latency_ms is not None:
        rec["latency_ms"] = latency_ms
    return rec


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoints", required=True, type=pathlib.Path)
    ap.add_argument("--operator", required=True)
    ap.add_argument("--network", required=True, choices=["mobile", "home"])
    ap.add_argument("--region", required=True, help="ISO 3166-2, e.g. RU-MOW")
    ap.add_argument("--probe-id", default="p1")
    ap.add_argument("--out", default="data/checks", type=pathlib.Path)
    ap.add_argument("--sing-box", default="sing-box")
    args = ap.parse_args(argv)

    up, _ = fetch(CONTROL_URL)
    if not up:
        # No network at all: a failed tunnel would say nothing about blocking.
        print("control request failed, nothing recorded")
        return 2

    endpoints = json.loads(args.endpoints.read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)
    for endpoint in endpoints:
        ok, ms = probe_endpoint(endpoint, args.sing_box)
        now = dt.datetime.now(MSK)
        rec = make_record(endpoint["protocol"], ok, ms, args, now)
        with (args.out / f"{now.date().isoformat()}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(rec)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
