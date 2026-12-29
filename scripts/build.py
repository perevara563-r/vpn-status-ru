#!/usr/bin/env python3
"""Validate check data, rebuild the status table in README.md and the static site.

Usage: python3 scripts/build.py [--root DIR] [--today YYYY-MM-DD] [--check]
"""
import argparse
import datetime as dt
import html
import json
import pathlib
import re
import shutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import sitegen  # noqa: E402

WINDOW_DAYS = 3      # checks older than this do not count towards the status
MIN_CHECKS = 3       # fewer checks in the window -> "no data"
OK_SHARE = 0.8       # share of successful checks for "works"
BLOCKED_SHARE = 0.2  # below this share -> "does not work"
MSK = dt.timezone(dt.timedelta(hours=3))

STATUS_RU = {
    "ok": "работает",
    "degraded": "с перебоями",
    "blocked": "не работает",
    "nodata": "нет данных",
}
STATUS_MARK = {"ok": "🟢", "degraded": "🟡", "blocked": "🔴", "nodata": "⚪"}
REGION_RE = re.compile(r"^RU-[A-Z]{2,3}$")
START, END = "<!-- status:start -->", "<!-- status:end -->"


def load_dict(root):
    return json.loads((root / "data" / "dict.json").read_text(encoding="utf-8"))


def validate(rec, d):
    """Return a list of problems with one check record."""
    errs = []
    for key in ("ts", "protocol", "operator", "network", "region", "ok", "source"):
        if key not in rec:
            errs.append(f"missing field {key}")
    if errs:
        return errs
    try:
        ts = dt.datetime.fromisoformat(rec["ts"])
        if ts.tzinfo is None:
            errs.append("ts has no time zone")
    except (TypeError, ValueError):
        errs.append("ts is not ISO 8601")
    if rec["protocol"] not in d["protocols"]:
        errs.append(f"unknown protocol {rec['protocol']}")
    if rec["operator"] not in d["operators"]:
        errs.append(f"unknown operator {rec['operator']}")
    if rec["network"] not in d["networks"]:
        errs.append(f"unknown network {rec['network']}")
    if rec["source"] not in d["sources"]:
        errs.append(f"unknown source {rec['source']}")
    if not isinstance(rec["region"], str) or not REGION_RE.match(rec["region"]):
        errs.append("region is not an ISO 3166-2 code like RU-MOW")
    if not isinstance(rec["ok"], bool):
        errs.append("ok is not true/false")
    return errs


def load_checks(root, d):
    checks, problems = [], []
    for path in sorted((root / "data" / "checks").glob("*.jsonl")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as e:
                problems.append(f"{path.name}:{n}: bad JSON ({e.msg})")
                continue
            errs = validate(rec, d)
            if errs:
                problems.append(f"{path.name}:{n}: " + "; ".join(errs))
            else:
                rec["_ts"] = dt.datetime.fromisoformat(rec["ts"])
                checks.append(rec)
    return checks, problems


def classify(ok, total):
    if total < MIN_CHECKS:
        return "nodata"
    share = ok / total
    if share >= OK_SHARE:
        return "ok"
    if share < BLOCKED_SHARE:
        return "blocked"
    return "degraded"


def summarize(checks, today):
    """Status per (protocol, operator) over the last WINDOW_DAYS days, today included."""
    first_day = today - dt.timedelta(days=WINDOW_DAYS - 1)
    cells = {}
    for rec in checks:
        day = rec["_ts"].astimezone(MSK).date()
        if not first_day <= day <= today:
            continue
        cell = cells.setdefault((rec["protocol"], rec["operator"]),
                                {"ok": 0, "total": 0, "last": None, "regions": set()})
        cell["total"] += 1
        cell["ok"] += 1 if rec["ok"] else 0
        cell["regions"].add(rec["region"])
        if cell["last"] is None or rec["_ts"] > cell["last"]:
            cell["last"] = rec["_ts"]
    for cell in cells.values():
        cell["status"] = classify(cell["ok"], cell["total"])
    return cells


def cell_text(cell):
    if cell is None or cell["status"] == "nodata":
        return f"{STATUS_MARK['nodata']} {STATUS_RU['nodata']}"
    return f"{STATUS_MARK[cell['status']]} {STATUS_RU[cell['status']]} ({cell['ok']}/{cell['total']})"


def used(cells, index, order):
    seen = {key[index] for key in cells}
    return [x for x in order if x in seen]


def markdown_table(cells, d, today):
    protocols = used(cells, 0, list(d["protocols"]))
    operators = used(cells, 1, list(d["operators"]))
    stamp = today.strftime("%d.%m.%Y")
    if not cells:
        return (f"Измерений за последние {WINDOW_DAYS} дня нет. Таблица появится, когда заработают пробы "
                f"([методика](METHODOLOGY.md)). Сборка от {stamp}.")
    lines = [f"Состояние на {stamp}, по проверкам за последние {WINDOW_DAYS} дня. "
             "В скобках: успешных проверок из всех.", "",
             "| Протокол | " + " | ".join(d["operators"][o] for o in operators) + " |",
             "|---|" + "---|" * len(operators)]
    for p in protocols:
        row = [cell_text(cells.get((p, o))) for o in operators]
        lines.append(f"| {d['protocols'][p]} | " + " | ".join(row) + " |")
    return "\n".join(lines)


def update_readme(root, block):
    path = root / "README.md"
    text = path.read_text(encoding="utf-8")
    if START not in text or END not in text:
        raise SystemExit("README.md has no status markers")
    head, rest = text.split(START, 1)
    tail = rest.split(END, 1)[1]
    new = f"{head}{START}\n{block}\n{END}{tail}"
    changed = new != text
    if changed:
        path.write_text(new, encoding="utf-8")
    return changed


def html_table(head, rows):
    out = ["<table><tr>" + "".join(f"<th>{html.escape(h)}</th>" for h in head) + "</tr>"]
    for row in rows:
        out.append("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>")
    return "\n".join(out + ["</table>"])


def last_text(cell):
    if not cell or not cell["last"]:
        return "—"
    return cell["last"].astimezone(MSK).strftime("%d.%m.%Y %H:%M МСК")


def build_site(root, cells, d, today):
    stamp = today.strftime("%d.%m.%Y")
    base = json.loads((root / "data" / "pages.json").read_text(encoding="utf-8"))["base_url"]
    protocols = used(cells, 0, list(d["protocols"]))
    operators = used(cells, 1, list(d["operators"]))
    note = (f"<p>Состояние на {stamp}, по проверкам за последние {WINDOW_DAYS} дня. "
            "В скобках: успешных проверок из всех.</p>")

    def link(kind, key):
        page = sitegen.operator_page(key) if kind == "operator" else key
        return f'<a href="{base}{kind}/{page}/">{html.escape(d[kind + "s"][key])}</a>'

    status = {"operators": {}, "lines": []}
    if cells:
        status["index"] = note + html_table(
            ["Протокол"] + [d["operators"][o] for o in operators],
            [[link("protocol", p)] + [html.escape(cell_text(cells.get((p, o)))) for o in operators]
             for p in protocols]) + "<p>По операторам: " + ", ".join(link("operator", o) for o in operators) + "</p>"
    for p in protocols:
        status[p] = note + html_table(["Оператор", "Состояние", "Последняя проверка"], [
            [link("operator", o), html.escape(cell_text(cells[(p, o)])), last_text(cells[(p, o)])]
            for o in operators if (p, o) in cells])
    for o in operators:
        status["operators"][o] = (d["operators"][o], note + html_table(
            ["Протокол", "Состояние", "Последняя проверка"], [
                [link("protocol", p), html.escape(cell_text(cells[(p, o)])), last_text(cells[(p, o)])]
                for p in protocols if (p, o) in cells]))
    for (p, o), c in sorted(cells.items()):
        status["lines"].append(f"- {d['protocols'][p]}, {d['operators'][o]}: {STATUS_RU[c['status']]} "
                               f"({c['ok']} из {c['total']} проверок, последняя {last_text(c)})")

    site = root / "site"
    shutil.rmtree(site, ignore_errors=True)
    sitegen.build(root, d, status)
    data = {
        "generated": today.isoformat(), "window_days": WINDOW_DAYS, "min_checks": MIN_CHECKS,
        "license": "CC BY 4.0",
        "cells": [{"protocol": p, "operator": o, "status": c["status"], "ok": c["ok"],
                   "total": c["total"], "regions": sorted(c["regions"]),
                   "last_check": c["last"].isoformat()} for (p, o), c in sorted(cells.items())],
    }
    (site / "status.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=pathlib.Path(__file__).resolve().parent.parent, type=pathlib.Path)
    ap.add_argument("--today", help="YYYY-MM-DD, Moscow time; default is now")
    ap.add_argument("--check", action="store_true", help="only validate the data")
    args = ap.parse_args(argv)
    today = dt.date.fromisoformat(args.today) if args.today else dt.datetime.now(MSK).date()

    d = load_dict(args.root)
    checks, problems = load_checks(args.root, d)
    for p in problems:
        print("ERROR", p, file=sys.stderr)
    if problems:
        return 1
    print(f"{len(checks)} checks are valid")
    if args.check:
        return 0
    cells = summarize(checks, today)
    update_readme(args.root, markdown_table(cells, d, today))
    build_site(args.root, cells, d, today)
    print(f"{len(cells)} protocol/operator pairs in the window")
    return 0


if __name__ == "__main__":
    sys.exit(main())
