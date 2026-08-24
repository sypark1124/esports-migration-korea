#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""tm_scrape.py — Transfermarkt 저속 수집기 (논문 ⑥ 게이트 A4).

무엇을 왜 받는가
  · 유입 = 리그·시즌별 **총 선수 / 외국인 수 / 외국인 비율**.
    K리그 연맹 공식 등록 현황과 대조하고, LCK·LPL 과 같은 층으로 맞춘다.
  · 유출 = 한국 국적 선수의 해외 리그 소속 수(별도 명령).

예의 규칙 (지키지 않으면 전체가 막힌다)
  · robots.txt 는 `User-agent: * / Allow: /` 이고 금지 대상은 wget 뿐이다.
    명시된 Crawl-delay 는 Slurp 용 2초지만 **여기서는 8초**를 쓴다.
  · 받은 페이지는 전부 캐시한다. **같은 URL 을 두 번 요청하지 않는다.**
  · 실패해도 즉시 재시도하지 않는다. 대기 후 최대 2회.

  python tm_scrape.py league --comp RSK1 --from 2010 --to 2026
  python tm_scrape.py show

인용 선례: 명왕성(2021) 『체육과학연구』 32(2) 가 Transfermarkt 를 근거로 인용했다.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(os.environ.get("ESPORTS_DATA_DIR") or r"G:\내 드라이브\_research_data")
OUT = BASE / "transfermarkt"
CACHE = OUT / "cache"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
DELAY = 8.0          # 초. 낮추지 말 것.
HOST = "https://www.transfermarkt.com"

COMPS = {"RSK1": "k-league-1", "RSK2": "k-league-2"}


def get(url: str, tries: int = 3) -> str:
    """캐시 우선. 캐시에 있으면 네트워크를 아예 건드리지 않는다."""
    CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    f = CACHE / (key + ".html")
    if f.exists():
        return f.read_text(encoding="utf-8", errors="replace")
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept-Language": "en-US,en;q=0.9",
                "Accept": "text/html,application/xhtml+xml"})
            html = urllib.request.urlopen(req, timeout=60).read().decode(
                "utf-8", "replace")
            f.write_text(html, encoding="utf-8")
            (CACHE / (key + ".url")).write_text(url, encoding="utf-8")
            time.sleep(DELAY)
            return html
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == tries - 1:
                print("   실패 {} — {}".format(url, e), file=sys.stderr)
                return ""
            wait = 30 * (attempt + 1)
            print("   재시도 {}/{} — {}s 대기".format(attempt + 1, tries, wait),
                  file=sys.stderr)
            time.sleep(wait)
    return ""


def _num(s):
    s = re.sub(r"[^\d.]", "", s or "")
    return float(s) if s else None


def parse_header(html: str) -> dict:
    """리그 페이지에서 팀 수 / 총 선수 / 외국인 수·비율을 뽑는다.

    🔴 **헤더 블록(`Number of teams` / `Players` / `Foreigners`)을 쓰면 안 된다.**
       그 블록은 `saison_id` 를 무시하고 **항상 현재 시즌값**을 보여 준다.
       실측: 2019~2026 을 다 받았는데 전부 461명·71명·15.4% 로 같았다.
       시즌을 반영하는 것은 **클럽 표**뿐이다(2019=476/44 · 2025=516/84).
    """
    flat = re.sub(r"\s+", " ", html)
    d = {}
    m = re.search(r"<title>(.*?)</title>", flat)
    d["page_title"] = m.group(1).strip() if m else ""
    clubs, tot, fo = [], 0, 0
    for r in re.findall(r'<tr class="(?:odd|even)">(.*?)</tr>', html, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)
        if len(tds) < 5:
            continue
        nm = re.sub(r"<[^>]+>", "", tds[1]).strip()
        squad = re.sub(r"<[^>]+>", "", tds[2]).strip()
        foreign = re.sub(r"<[^>]+>", "", tds[4]).strip()
        if not squad.isdigit():
            continue
        clubs.append(nm)
        tot += int(squad)
        fo += int(foreign) if foreign.isdigit() else 0
    d["teams"] = len(clubs) or None
    d["players"] = tot or None
    d["foreigners"] = fo if clubs else None
    d["foreign_pct"] = round(fo / tot * 100, 1) if tot else None
    return d


def cmd_league(a) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    slug = COMPS.get(a.comp, a.comp.lower())
    rows = []
    for yr in range(a.frm, a.to + 1):
        url = "{}/{}/startseite/wettbewerb/{}/plus/?saison_id={}".format(
            HOST, slug, a.comp, yr)
        html = get(url)
        if not html:
            continue
        d = parse_header(html)
        d.update(comp=a.comp, saison_id=yr, url=url)
        rows.append(d)
        print("  {} {}  팀 {}  선수 {}  외국인 {} ({}%)  [{}]".format(
            a.comp, yr, d["teams"], d["players"], d["foreigners"],
            d["foreign_pct"], d["page_title"][:28]))
    if not rows:
        print("수집 0건")
        return 1
    f = OUT / "tm_league_season.csv"
    old = []
    if f.exists():
        with f.open(encoding="utf-8-sig") as fh:
            old = [r for r in csv.DictReader(fh)
                   if not (r["comp"] == a.comp
                           and a.frm <= int(r["saison_id"]) <= a.to)]
    fields = ["comp", "saison_id", "page_title", "teams", "players",
              "foreigners", "foreign_pct", "url"]
    with f.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(old)
        w.writerows([{k: r.get(k) for k in fields} for r in rows])
    print("-> {}".format(f))
    return 0


def cmd_show(a) -> int:
    f = OUT / "tm_league_season.csv"
    if not f.exists():
        print("아직 없음")
        return 1
    with f.open(encoding="utf-8-sig") as fh:
        rows = sorted(csv.DictReader(fh),
                      key=lambda r: (r["comp"], int(r["saison_id"])))
    print("{:<7}{:>7}{:>7}{:>9}{:>11}{:>9}".format(
        "리그", "시즌", "팀", "총선수", "외국인", "비율%"))
    for r in rows:
        print("{:<7}{:>7}{:>7}{:>9}{:>11}{:>9}".format(
            r["comp"], r["saison_id"], r["teams"] or "-", r["players"] or "-",
            r["foreigners"] or "-", r["foreign_pct"] or "-"))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("league")
    p.add_argument("--comp", default="RSK1")
    p.add_argument("--from", dest="frm", type=int, default=2010)
    p.add_argument("--to", type=int, default=2026)
    p.set_defaults(fn=cmd_league)
    sub.add_parser("show").set_defaults(fn=cmd_show)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
