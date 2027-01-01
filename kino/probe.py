"""Entwicklungshilfe: lädt Kinoseiten, speichert bereinigtes HTML und gefundene JSON-Abrufe in debug/kino."""
import json, re, sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36 dabei-events-hh/0.1 (private, nicht-kommerziell)")
OUT = Path("debug/kino"); OUT.mkdir(parents=True, exist_ok=True)
robots = {}
def allowed(u):
    b = "{0.scheme}://{0.netloc}".format(urlsplit(u))
    if b not in robots:
        rp = RobotFileParser()
        try:
            r = requests.get(b + "/robots.txt", headers={"User-Agent": UA}, timeout=20)
            rp.parse(r.text.splitlines() if r.ok else [])
        except Exception: rp.parse([])
        robots[b] = rp
    return robots[b].can_fetch("dabei-events-hh", u)
mask = lambda s: re.sub(r"(?i)((?:api[-_]?key|token|secret|authorization)[\"']?\s*[:=]\s*[\"']?)[\w.\-]{12,}", r"\1XXX", re.sub(r"(AIza|sk_|pk_|eyJ)[\w.\-]{15,}", "XXX", s))
def slug(u): return re.sub(r"[^a-zA-Z0-9]+", "_", u.split("://")[1])[:110]
report = []
RAW = [l.split(" ", 1) for l in Path("kino/probe_raw.txt").read_text().splitlines() if l.strip()]
for i, (u, *body) in enumerate(RAW):
    row = {"url": u, "raw": i, "json": []}; report.append(row)
    try:
        row["robots"] = allowed(u)
        if u.endswith("robots.txt"): row["robots"] = True
        if not row["robots"]: continue
        h = {"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9"}
        r = requests.post(u, json=json.loads(body[0]), headers=h, timeout=30) if body else requests.get(u, headers=h, timeout=30)
        row["status"] = r.status_code; row["final"] = r.url
        t = mask(r.text)
        if "html" in r.headers.get("content-type", ""):
            s = BeautifulSoup(t, "lxml")
            for x in s(["style", "svg", "noscript"]): x.decompose()
            t = str(s)
        (OUT / f"raw{i}.txt").write_text(t[:900000])
    except Exception as e: row["error"] = str(e)[:300]
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    for u in Path("kino/probe.txt").read_text().split():
        row = {"url": u}; report.append(row)
        try:
            row["robots"] = allowed(u)
            if not row["robots"]: continue
            ctx = b.new_context(user_agent=UA, locale="de-DE", timezone_id="Europe/Berlin"); pg = ctx.new_page(); js = []
            def on(r):
                try:
                    if r.request.resource_type in ("xhr", "fetch") and "json" in r.headers.get("content-type", ""):
                        js.append((r.url, r.request.method, r.request.post_data, r.text()))
                except Exception: pass
            pg.on("response", on)
            r = pg.goto(u, timeout=45000, wait_until="domcontentloaded"); pg.wait_for_timeout(6000)
            row["status"] = r.status; row["final"] = pg.url; row["title"] = pg.title()
            raw = r.text(); s = BeautifulSoup(pg.content(), "lxml")
            row["ld"] = len(s.find_all("script", type="application/ld+json"))
            keep = [x.extract() for x in s.find_all("script") if x.get("type") in ("application/ld+json", "application/json") or len(x.string or "") > 3000]
            for t in s(["script", "style", "noscript", "svg", "iframe", "template"]): t.decompose()
            row["times"] = len(re.findall(r"\b\d\d[:.]\d\d\b", s.get_text(" ")))
            n = slug(u)
            (OUT / f"{n}.html").write_text(mask(str(s))[:1500000])
            if keep: (OUT / f"{n}.scripts.txt").write_text("\n=====\n".join(mask(str(k))[:600000] for k in keep))
            row["json"] = []
            for i, (ju, m, pd, t) in enumerate(js):
                if re.search(r"consent|cookie|google|facebook|usercentrics|sentry|analytics", ju): continue
                row["json"].append([mask(ju), m, mask((pd or "")[:500]), len(t)])
                if len(t) > 400: (OUT / f"{n}.{i}.json").write_text(mask(t)[:1500000])
            ctx.close()
        except Exception as e: row["error"] = str(e)[:300]
(OUT / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
