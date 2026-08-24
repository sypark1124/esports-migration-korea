#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""kleague_foreign.py — K리그 외국인 선수 명단을 위키백과에서 전수 수확한다.

논문 ⑥ 게이트 A4(K리그 대칭). LCK/LPL 과 **같은 층의 지표**를 얻는 것이 목적이다.

  · LCK/LPL 쪽 지표 = 리그 로스터의 외국 국적 비율(재적, stock)
  · K리그 쪽도 같은 층으로 맞춰야 「102명 vs 1명」 같은 분모 다른 비교를 피한다

출처 = ko.wikipedia 「K리그1의 외국인 선수 목록」·「K리그2의 외국인 선수 목록」
(한국프로축구연맹 공식 등록 기준으로 편집된 문서).

  python kleague_foreign.py fetch    # 위키텍스트 원문 저장
  python kleague_foreign.py parse    # 표 파싱 → CSV

⚠️ 위키백과는 2차 자료다. 논문에 쓸 최종 수치는 연맹 공식 자료로 대조해야 한다.
   여기서는 **규모와 추세를 잡는 용도**로만 쓴다.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

API = "https://ko.wikipedia.org/w/api.php"
UA = "kb-esports-migration/0.2 (academic research; sypark1124@gmail.com)"
BASE = Path(os.environ.get("ESPORTS_DATA_DIR") or r"G:\내 드라이브\_research_data")
OUT = BASE / "kleague_foreign"
RAW = OUT / "raw"

PAGES = {
    "K1": "K리그1의 외국인 선수 목록",
    "K2": "K리그2의 외국인 선수 목록",
}


def wikitext(title: str) -> str:
    p = {"action": "parse", "page": title, "prop": "wikitext",
         "format": "json", "formatversion": "2"}
    url = API + "?" + urllib.parse.urlencode(p)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    d = json.loads(urllib.request.urlopen(req, timeout=90).read().decode("utf-8"))
    if "error" in d:
        raise RuntimeError("{}: {}".format(title, d["error"].get("info")))
    return d["parse"]["wikitext"]


def cmd_fetch(a) -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    for key, title in PAGES.items():
        t = wikitext(title)
        (RAW / (key + ".wiki")).write_text(t, encoding="utf-8")
        print("{}  {}  {:,}자".format(key, title, len(t)))
        time.sleep(1)
    return 0


def cmd_parse(a) -> int:
    for key in PAGES:
        f = RAW / (key + ".wiki")
        if not f.exists():
            print("⚠️ {} 없음 — fetch 먼저".format(f))
            continue
        t = f.read_text(encoding="utf-8")
        print("=" * 70)
        print("{}  {:,}자".format(key, len(t)))
        secs = re.findall(r"^(==+)\s*(.+?)\s*==+\s*$", t, re.M)
        print("  섹션 {}개: {}".format(
            len(secs), [s[1] for s in secs][:12]))
        print("  표(wikitable) {}개".format(t.count("{|")))
        print("  표 행(|-) {}개".format(t.count("\n|-")))
        # 첫 표 머리 미리보기 — 컬럼 구조 파악용
        i = t.find("{|")
        print("  --- 첫 표 미리보기 ---")
        for line in t[i:i + 900].splitlines()[:22]:
            print("   ", line)
    return 0


SEC = re.compile(r"^===\s*(?:\{\{국기그림\|[^}]*\}\})?\s*(.+?)\s*===\s*$", re.M)
ITEM = re.compile(r"^\*\s*(.+)$", re.M)
LINK = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
SPELL = re.compile(r"(\d{4})\s*(?:[–—-]\s*(\d{4})?)?")


def _clean(s: str) -> str:
    s = re.sub(r"<ref.*?(?:/>|</ref>)", "", s, flags=re.S)
    s = s.replace("'''", "").strip()
    return s


def cmd_build(a) -> int:
    import collections
    import csv
    OUT.mkdir(parents=True, exist_ok=True)
    rows, cur_year = [], 2026
    for key in PAGES:
        t = (RAW / (key + ".wiki")).read_text(encoding="utf-8")
        # 섹션(국가) 경계로 자른다
        marks = [(m.start(), m.group(1)) for m in SEC.finditer(t)]
        for idx, (pos, country) in enumerate(marks):
            end = marks[idx + 1][0] if idx + 1 < len(marks) else len(t)
            body = t[pos:end]
            for m in ITEM.finditer(body):
                line = _clean(m.group(1))
                note_dual = "복수국적" in line
                line = line.split("※")[0]
                lk = LINK.search(line)
                if not lk:
                    continue
                player = (lk.group(2) or lk.group(1)).split("/")[-1].strip()
                # 첫 괄호 그룹 = 소속 이력
                pi = line.find("(", lk.end())
                if pi < 0:
                    continue
                spells = line[pi + 1:line.rfind(")")] if ")" in line else ""
                for chunk in spells.split(","):
                    ym = SPELL.search(chunk)
                    if not ym:
                        continue
                    y0 = int(ym.group(1))
                    y1 = int(ym.group(2)) if ym.group(2) else (
                        cur_year if re.search(r"\d{4}\s*[–—-]\s*(?!\d)", chunk)
                        else y0)
                    cl = LINK.search(chunk)
                    club = (cl.group(2) or cl.group(1)) if cl else ""
                    for y in range(y0, min(y1, cur_year) + 1):
                        rows.append(dict(league=key, country=country,
                                         player=player, year=y,
                                         club=club, dual=int(note_dual)))
    with (OUT / "kleague_foreign_player_seasons.csv").open(
            "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    agg = collections.defaultdict(lambda: {"p": set(), "c": set(), "n": set()})
    for r in rows:
        a_ = agg[(r["league"], r["year"])]
        a_["p"].add(r["player"])
        a_["c"].add(r["club"])
        a_["n"].add(r["country"])
    print("\n{:<5}{:>6}{:>10}{:>8}{:>8}".format("리그", "연도", "외국인", "구단", "국적수"))
    for (lg, y), v in sorted(agg.items()):
        if y < 2010:
            continue
        print("{:<5}{:>6}{:>10}{:>8}{:>8}".format(
            lg, y, len(v["p"]), len(v["c"]), len(v["n"])))
    tot = {r["player"] for r in rows}
    print("\n총 고유 외국인 선수 {:,}명 · 선수-시즌 {:,}건".format(len(tot), len(rows)))
    print("-> {}".format(OUT / "kleague_foreign_player_seasons.csv"))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch").set_defaults(fn=cmd_fetch)
    sub.add_parser("parse").set_defaults(fn=cmd_parse)
    sub.add_parser("build").set_defaults(fn=cmd_build)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
