"""Build the static site from README, docs/ and the check data. No dependencies."""
import html
import json
import posixpath
import re
import subprocess

# How a protocol is named in docs/timeline.md
MATCH = {
    "vless-reality": r"VLESS|Reality", "shadowsocks": r"Shadowsocks", "trojan": r"Trojan",
    "hysteria2": r"Hysteria", "wireguard": r"WireGuard", "amneziawg": r"AmneziaWG", "openvpn": r"OpenVPN",
}
# Pages in docs/operators/: how the operators are named in the timeline, their codes in dict.json
OPERATORS = {
    "mts": ("МТС", r"МТС", ("mts",)), "megafon": ("МегаФон", r"МегаФон", ("megafon",)),
    "beeline": ("Билайн", r"Билайн", ("beeline",)), "rostelecom": ("Ростелеком", r"Ростелеком", ("rostelecom",)),
    "t2-yota": ("Т2 и Yota", r"Tele2|Т2|Yota", ("t2", "yota")),
}
LATEST = 6  # events shown on the "not working" page
LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")

PAGE = """<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
{head}
<style>
body{{font:17px/1.6 system-ui,sans-serif;max-width:56rem;margin:0 auto;padding:1rem;color:#1a1a1a;background:#fff}}
nav a{{margin-right:1rem}}h1{{line-height:1.25}}h2{{margin-top:2rem;line-height:1.3}}
.t{{overflow-x:auto}}table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #ccc;padding:.4rem .6rem;text-align:left;vertical-align:top}}
a{{color:#0b57d0}}footer{{margin-top:3rem;color:#555;font-size:.9rem}}
@media(prefers-color-scheme:dark){{body{{color:#e8e8e8;background:#111}}td,th{{border-color:#444}}a{{color:#8ab4f8}}footer{{color:#aaa}}}}
</style></head><body>
<nav>{nav}</nav>
<main>
{body}
</main>
<footer>{footer}</footer>
</body></html>
"""


def inline(text, resolve):
    """Links, bold and code of one Markdown line as HTML."""
    out = html.escape(text, quote=False)
    out = LINK_RE.sub(lambda m: f'<a href="{html.escape(resolve(html.unescape(m[2])))}">{m[1]}</a>', out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", out)


def cells_of(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def render(md, resolve):
    """The Markdown subset this repository uses: headings, paragraphs, lists, tables."""
    out, lines, i = [], md.splitlines(), 0
    item = re.compile(r"^(?:-|(\d+)\.) (.*)")
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.startswith("<!--"):
            i += 1
        elif line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            out.append(f"<h{level}>{inline(line[level:].strip(), resolve)}</h{level}>")
            i += 1
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(cells_of(lines[i]))
                i += 1
            out.append(table(rows[0], rows[2:], resolve))
        elif item.match(line):
            tag, items = ("ol" if item.match(line)[1] else "ul"), []
            while i < len(lines) and (item.match(lines[i]) or (lines[i].startswith("  ") and lines[i].strip())):
                m = item.match(lines[i])
                if m:
                    items.append(m[2])
                else:
                    items[-1] += " " + lines[i].strip()
                i += 1
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x, resolve)}</li>" for x in items) + f"</{tag}>")
        else:
            para = []
            while i < len(lines) and lines[i].strip() and not re.match(r"#|\||<!--|- |\d+\. ", lines[i]):
                para.append(lines[i].strip())
                i += 1
            if not para:  # a line that only looks like a block start
                para, i = [line.strip()], i + 1
            out.append(f"<p>{inline(' '.join(para), resolve)}</p>")
    return "\n".join(out)


def table(head, rows, resolve):
    out = ['<div class="t"><table><tr>' + "".join(f"<th>{inline(h, resolve)}</th>" for h in head) + "</tr>"]
    out += ["<tr>" + "".join(f"<td>{inline(c, resolve)}</td>" for c in row) + "</tr>" for row in rows]
    return "\n".join(out + ["</table></div>"])


def operator_page(code):
    """Page slug for an operator code; some operators share a page."""
    return next((slug for slug, (_, _, codes) in OPERATORS.items() if code in codes), code)


def section(md, heading):
    """Text under one level-2 heading, without the heading."""
    m = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", md, re.M | re.S)
    if not m:
        raise SystemExit(f"section not found: {heading}")
    return m[1]


def timeline_rows(md):
    rows, year = [], ""
    for line in md.splitlines():
        if line.startswith("## "):
            year = line[3:].strip()
        elif line.startswith("|") and not line.startswith(("| Дата", "|---")):
            date, event, source = cells_of(line)
            rows.append({"period": year, "date": date, "event": event, "source": source})
    return rows


def last_change(root, *files):
    """Date of the last commit that touched the files, daily table refreshes aside; None outside a git checkout."""
    try:
        res = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%cs", "--invert-grep",
                              "--grep=^chore refresh status table", "--", *files],
                             capture_output=True, text=True)
    except OSError:
        return None
    return res.stdout.strip() or None


def build(root, d, status):
    """Write the reference pages. `status` holds HTML of the measurement tables, if there are any."""
    conf = json.loads((root / "data" / "pages.json").read_text(encoding="utf-8"))
    base, repo, site = conf["base_url"], conf["repo_url"], root / "site"
    urls = {"README.md": "", "README.en.md": "en/", "docs/timeline.md": "timeline/",
            "METHODOLOGY.md": "methodology/"}
    urls.update({f"docs/protocols/{p}.md": f"protocol/{p}/" for p in d["protocols"]})
    urls["docs/not-working.md"] = "vpn-not-working/"
    urls.update({f"docs/operators/{o}.md": f"operator/{o}/" for o in OPERATORS})
    sitemap = []

    def read(src):
        return (root / src).read_text(encoding="utf-8")

    def resolver(src):
        def resolve(href):
            if re.match(r"[a-z]+:|#", href):
                return href
            target = posixpath.normpath(posixpath.join(posixpath.dirname(src), href))
            return base + urls[target] if target in urls else f"{repo}/blob/main/{target}"
        return resolve

    def write(rel, meta, body, *, files=(), lang="ru", ld=(), index=True):
        url = base + rel
        changed = last_change(root, *files) if files else None
        tags = []
        if index:
            sitemap.append((url, changed))
            tags += [f'<link rel="canonical" href="{url}">',
                     f'<meta property="og:title" content="{html.escape(meta["title"])}">',
                     f'<meta property="og:description" content="{html.escape(meta["description"])}">',
                     f'<meta property="og:url" content="{url}">', '<meta property="og:type" content="website">',
                     '<meta property="og:site_name" content="VPN Status RU">']
        else:
            tags.append('<meta name="robots" content="noindex">')
        if rel in ("", "en/"):
            tags += [f'<link rel="alternate" hreflang="ru" href="{base}">',
                     f'<link rel="alternate" hreflang="en" href="{base}en/">']
        if rel == "":
            for name, key in (("google-site-verification", "google_verification"),
                              ("yandex-verification", "yandex_verification")):
                if conf.get(key):
                    tags.append(f'<meta name="{name}" content="{html.escape(conf[key])}">')
        for block in ld:
            data = json.dumps({"@context": "https://schema.org", **block}, ensure_ascii=False)
            tags.append('<script type="application/ld+json">' + data.replace("<", "\\u003c") + "</script>")
        if lang == "en":
            menu = [("", "VPN Status RU"), ("timeline/", "Timeline (RU)")]
            footer = ('Maintained by <a href="https://vpnzamer.com/">vpnzamer</a>. Data: CC BY 4.0. '
                      f'<a href="{repo}">GitHub</a>')
        else:
            menu = [("", "VPN Status RU"), ("vpn-not-working/", "Не работает VPN"), ("timeline/", "Хронология"), ("methodology/", "Методика"), ("en/", "English")]
            footer = ('Проект ведёт <a href="https://vpnzamer.com/">vpnzamer</a>. Данные открыты по лицензии '
                      f'CC BY 4.0: <a href="{base}timeline.json">timeline.json</a>, '
                      f'<a href="{base}status.json">status.json</a>. <a href="{repo}">Репозиторий на GitHub</a>.')
            if changed:
                footer += " Обновлено: " + ".".join(reversed(changed.split("-"))) + "."
        path = site / rel / "index.html" if not rel.endswith(".html") else site / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(PAGE.format(
            lang=lang, title=html.escape(meta["title"]), desc=html.escape(meta["description"]),
            head="\n".join(tags), body=body, footer=footer,
            nav=" ".join(f'<a href="{base}{u}">{t}</a>' for u, t in menu)), encoding="utf-8")

    def crumbs(name, rel):
        return {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "VPN Status RU", "item": base},
            {"@type": "ListItem", "position": 2, "name": name, "item": base + rel}]}

    pages, publisher = conf["pages"], {"@type": "Organization", "name": "vpnzamer", "url": "https://vpnzamer.com/"}
    timeline = read("docs/timeline.md")
    rows = timeline_rows(timeline)
    in_timeline = resolver("docs/timeline.md")

    def events(picked):
        return table(["Дата", "Что произошло", "Источник"],
                     [[r["date"], r["event"], r["source"]] for r in picked], in_timeline)

    # Main page
    readme, link = read("README.md"), resolver("README.md")
    year = max(r["period"] for r in rows)
    intro = readme.split("\n## ", 1)[0].split("\n\n")
    body = render("\n\n".join(p for p in intro if "](README.en.md)" not in p), link)
    body += "\n<h2>Не работает VPN: с чего начать</h2>\n"
    body += render(section(readme, "Не работает VPN: с чего начать"), link)
    body += "\n<h2>Какие VPN-протоколы блокируют в России</h2>\n"
    body += render(section(readme, "Какие VPN-протоколы блокируют"), link)
    if status.get("index"):
        body += "\n<h2>Измерения у операторов</h2>\n" + status["index"]
    body += (f"\n<h2>Блокировки VPN в России в {year} году</h2>\n" + events([r for r in rows if r["period"] == year])
             + f'\n<p><a href="{base}timeline/">Вся хронология с 2017 года</a></p>\n<h2>Чего здесь нет</h2>\n'
             + render(section(readme, "Чего здесь нет"), link))
    site_files = ("README.md", "docs/timeline.md")
    dataset = {"@type": "Dataset", "name": "Хронология блокировок VPN-протоколов в России",
               "alternateName": ["VPN Status RU", "vpn-status-ru"], "description": pages["timeline"]["description"],
               "url": base + "timeline/", "sameAs": repo, "inLanguage": "ru", "isAccessibleForFree": True,
               "license": "https://creativecommons.org/licenses/by/4.0/", "creator": publisher,
               "spatialCoverage": "Россия", "temporalCoverage": "2017/..",
               "distribution": [{"@type": "DataDownload", "encodingFormat": "application/json",
                                 "contentUrl": base + "timeline.json"}]}
    write("", pages["index"], body, files=site_files, ld=[
        {"@type": "WebSite", "name": "VPN Status RU", "alternateName": "vpn-status-ru", "url": base,
         "inLanguage": "ru", "publisher": publisher}])

    write("timeline/", pages["timeline"], render(timeline, in_timeline), files=["docs/timeline.md"],
          ld=[dataset, crumbs("Хронология", "timeline/")])
    write("methodology/", pages["methodology"], render(read("METHODOLOGY.md"), resolver("METHODOLOGY.md")),
          files=["METHODOLOGY.md"], ld=[crumbs("Методика", "methodology/")])
    en = "\n\n".join(p for p in read("README.en.md").split("\n\n") if "](README.md)" not in p)
    write("en/", pages["en"], render(en, resolver("README.en.md")), files=["README.en.md"], lang="en")

    src = "docs/not-working.md"
    body = (render(read(src), resolver(src)) + "\n<h2>Последние события</h2>\n" + events(rows[::-1][:LATEST])
            + f'\n<p><a href="{base}timeline/">Вся хронология с 2017 года</a></p>')
    write("vpn-not-working/", pages["not-working"], body, files=[src, "docs/timeline.md"],
          ld=[crumbs("Не работает VPN", "vpn-not-working/")])

    measured = status.get("operators", {})
    for slug, (name, pattern, codes) in OPERATORS.items():
        src, rel = f"docs/operators/{slug}.md", f"operator/{slug}/"
        body = render(read(src), resolver(src))
        for code in codes:
            if code in measured:
                body += f"\n<h2>Измерения: {html.escape(measured[code][0])}</h2>\n{measured[code][1]}"
        body += (f"\n<h2>Источники: события, где назван оператор {html.escape(name)}</h2>\n"
                 + events([r for r in rows if re.search(pattern, r["event"])][::-1]))
        body += "\n<h2>Другие операторы</h2>\n<ul>" + "".join(
            f'<li><a href="{base}operator/{o}/">Не работает VPN: {html.escape(v[0])}</a></li>'
            for o, v in OPERATORS.items() if o != slug) + "</ul>"
        write(rel, pages[f"operator/{slug}"], body, files=[src, "docs/timeline.md"], ld=[crumbs(name, rel)])

    for p, name in d["protocols"].items():
        src, rel = f"docs/protocols/{p}.md", f"protocol/{p}/"
        body = render(read(src), resolver(src))
        if status.get(p):
            body += "\n<h2>Измерения у операторов</h2>\n" + status[p]
        picked = [r for r in rows if re.search(MATCH[p], r["event"])]
        if picked:
            body += f"\n<h2>Источники: события с {html.escape(name)}</h2>\n" + events(picked)
        body += "\n<h2>Другие протоколы</h2>\n<ul>" + "".join(
            f'<li><a href="{base}protocol/{q}/">{html.escape(n)}</a></li>'
            for q, n in d["protocols"].items() if q != p) + "</ul>"
        write(rel, pages[p], body, files=[src, "docs/timeline.md"] if picked else [src], ld=[crumbs(name, rel)])

    for o, (name, block) in measured.items():
        if operator_page(o) in OPERATORS:
            continue
        title = f"Какие VPN-протоколы работают на {name}"
        write(f"operator/{o}/", {"title": title, "description": f"{name}: результаты проверок VPN-протоколов."},
              f"<h1>{html.escape(title)}</h1>\n{block}")

    write("404.html", {"title": "Страница не найдена", "description": "Такой страницы нет."},
          f'<h1>Такой страницы нет</h1>\n<p><a href="{base}">На главную</a></p>', index=False)

    (site / "timeline.json").write_text(json.dumps(
        {"license": "CC BY 4.0", "source": base + "timeline/", "events": [
            {"period": r["period"], "date": r["date"], "event": r["event"],
             "sources": [{"name": n, "url": u} for n, u in LINK_RE.findall(r["source"])]} for r in rows]},
        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (site / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"<url><loc>{u}</loc>" + (f"<lastmod>{c}</lastmod>" if c else "") + "</url>\n" for u, c in sitemap)
        + "</urlset>\n", encoding="utf-8")
    llms = ["# VPN Status RU", "", "> " + pages["index"]["description"] + " Лицензия данных: CC BY 4.0.", "",
            "## Страницы", ""]
    for key, rel in [("not-working", "vpn-not-working/"), ("timeline", "timeline/")] + [
            (f"operator/{o}", f"operator/{o}/") for o in OPERATORS] + [(p, f"protocol/{p}/") for p in d["protocols"]] + [
            ("methodology", "methodology/")]:
        llms.append(f"- [{pages[key]['title']}]({base}{rel}): {pages[key]['description']}")
    if status.get("lines"):
        llms += ["", "## Измерения", ""] + status["lines"]
    (site / "llms.txt").write_text("\n".join(llms) + "\n", encoding="utf-8")
