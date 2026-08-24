#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""bw_liquipedia.py — StarCraft: Brood War 한국 대회의 국적 구성 (논문 ⑥ 게이트 A3 / 가설 H4·R1-bis).

무엇을 재는가
  LoL 쪽에서 「한국 리그 로스터의 외국 국적 비율」을 쟀다. BW 는 개인 종목이라
  로스터가 아니라 **한국에서 열린 대회의 출전자 국적 구성**이 대응 지표다.

왜 중요한가 — 이게 언어 가설의 판별 실험이다
  · BW = 1v1. 인게임 의사소통 부하가 사실상 0.
  · LoL = 5인 협응. 언어 부하 최대.
  언어가 유입을 막는 원인이라면 두 종목의 외국인 비율이 뚜렷이 달라야 한다.
  같으면 언어가 아니라 다른 것이 작동한다.

데이터 출처 · 라이선스 (필수 표기)
  Data from Liquipedia StarCraft Brood War Wiki (https://liquipedia.net/starcraft),
  retrieved via the Liquipedia DB API v3, licensed CC BY-SA 3.0.
  🔴 이 도구는 LPDB API 만 사용한다. liquipedia.net 직접 스크래핑은
     이용약관 위반이며 IP 영구 밴 사유다. 절대 추가하지 말 것.

  python bw_liquipedia.py harvest   # tournament / placement / player 전수
  python bw_liquipedia.py build     # 한국 대회 × 연도 × 국적 집계
"""
from __future__ import annotations

import argparse
import collections
import csv
import gzip
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import re
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

API = "https://api.liquipedia.net/api/v3"
WIKI = "starcraft"
UA = "kb-esports-migration/0.3 (academic research; sypark1124@gmail.com)"
KEYFILE = Path(os.path.expanduser("~/.liquipedia_api.json"))
BASE = Path(os.environ.get("ESPORTS_DATA_DIR") or r"G:\내 드라이브\_research_data")
OUT = BASE / "bw_liquipedia"
RAW = OUT / "raw"
PAGE = 1000        # API 최대
SLEEP = 0.8

# 🔴 「한국 개최 대회」 != 「한국 국내 리그」.
#    첫 집계에서 2009년 외국인 비율이 19.1% 로 나왔는데, 전부 IEF 2009 ·
#    WCG 2001~2003 · ESWC Masters Cheonan 같은 **한국에서 열린 국제대회**였다.
#    같은 종류의 오독을 이번 프로젝트에서만 네 번 밟았다(OGN 초청팀 ·
#    teams.jsonl 누락 42팀 · LoL 리그 개명 · 여기).
INTL = re.compile(
    r"(World Cyber Games|WCG|IEF|ESWC|International|Intel Extreme|BlizzCon|"
    r"Asian Games|Global)", re.I)
# 온라인 대회는 전 세계가 참가할 수 있어 「한국 노동시장 진입」 신호가 아니다.
# 오프라인만 남긴다(오프라인 예선은 한국에 와야 나갈 수 있으므로 포함).
OFFLINE_ONLY = True


def _key() -> str:
    return json.loads(KEYFILE.read_text(encoding="utf-8"))["api_key"]


def q(ep: str, tries: int = 3, **kw) -> dict:
    p = "&".join("{}={}".format(a, urllib.parse.quote(str(b)))
                 for a, b in kw.items())
    url = "{}/{}?wiki={}&{}".format(API, ep, WIKI, p)
    for attempt in range(tries):
        try:
            r = urllib.request.Request(url, headers={
                "Authorization": "Apikey " + _key(),
                "Accept-Encoding": "gzip", "User-Agent": UA})
            resp = urllib.request.urlopen(r, timeout=120)
            raw = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            d = json.loads(raw.decode("utf-8"))
            if d.get("warning"):
                print("    warning:", d["warning"], file=sys.stderr)
            return d
        except urllib.error.HTTPError as e:
            body = e.read()
            try:
                body = gzip.decompress(body)
            except Exception:
                pass
            print("    HTTP {} — {}".format(e.code, body.decode("utf-8", "replace")[:220]),
                  file=sys.stderr)
            raise
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            if attempt == tries - 1:
                raise
            w = 5 * (attempt + 1)
            print("    재시도 {}/{} ({}) — {}s".format(attempt + 1, tries, e, w),
                  file=sys.stderr)
            time.sleep(w)
    return {}


def page_all(ep: str, **kw) -> list:
    rows, off = [], 0
    while True:
        d = q(ep, limit=PAGE, offset=off, **kw)
        got = d.get("result") or []
        rows += got
        if len(got) < PAGE:
            break
        off += PAGE
        if off % 5000 == 0:
            print("      … {:,}행".format(len(rows)))
        time.sleep(SLEEP)
    return rows


def _w(name: str, rows: list) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / name).write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows),
        encoding="utf-8")
    print("   {:,}행 -> {}".format(len(rows), RAW / name))


def cmd_harvest(a) -> int:
    print("① tournament")
    _w("tournaments.jsonl", page_all(
        "tournament",
        query="pagename,name,shortname,seriespage,startdate,enddate,locations,"
              "liquipediatier,liquipediatiertype,type,game,participantsnumber"))
    print("② player")
    _w("players.jsonl", page_all(
        "player", query="id,pagename,name,nationality,birthdate,status"))
    print("③ placement (개인전만)")
    _w("placements.jsonl", page_all(
        "placement",
        query="pagename,parent,tournament,date,startdate,placement,"
              "opponentname,opponenttype,liquipediatier,mode,game",
        conditions="[[opponenttype::solo]]"))
    return 0


def _load(name: str) -> list:
    f = RAW / name
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]


def cmd_build(a) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    tours = _load("tournaments.jsonl")
    players = _load("players.jsonl")
    places = _load("placements.jsonl")
    print("대회 {:,} · 선수 {:,} · 개인전 기록 {:,}".format(
        len(tours), len(players), len(places)))

    # 한국 국내 대회 — locations = {"region1":"Korea","country1":"kr"}
    kr_pages, tinfo, drop_intl, drop_online = set(), {}, 0, 0
    for t in tours:
        loc = t.get("locations") or {}
        cs = {str(v).lower() for k_, v in loc.items()
              if k_.startswith("country")}
        tinfo[t.get("pagename")] = t
        if "kr" not in cs:
            continue
        nm = "{} {}".format(t.get("name") or "", t.get("seriespage") or "")
        if INTL.search(nm):
            drop_intl += 1
            continue
        if OFFLINE_ONLY and "offline" not in (t.get("type") or "").lower():
            drop_online += 1
            continue
        kr_pages.add(t.get("pagename"))
    print("한국 국내·오프라인 대회 {:,}개 (국제대회 제외 {:,} · 온라인 제외 {:,})"
          .format(len(kr_pages), drop_intl, drop_online))

    # 국적 — id 와 pagename 양쪽으로 색인(대소문자 무시)
    nat = {}
    for p in players:
        for keyf in ("id", "pagename"):
            v = str(p.get(keyf) or "").lower()
            if v:
                nat.setdefault(v, p.get("nationality") or "")

    def _norm(x):
        """'Shuttle (Player)' 처럼 동명이인 구분 접미사가 붙은 표기를 벗긴다."""
        return re.sub(r"\s*\([^)]*\)\s*$", "", str(x or "")).strip().lower()

    rows, unknown = [], collections.Counter()
    for pl in places:
        page = pl.get("parent") or pl.get("pagename")
        if page not in kr_pages:
            continue
        who = str(pl.get("opponentname") or "")
        if who in ("TBD", ""):
            continue
        n = nat.get(who.lower()) or nat.get(_norm(who)) or ""
        if not n:
            unknown[who] += 1
        d = str(pl.get("date") or pl.get("startdate") or "")[:10]
        rows.append(dict(
            year=d[:4], date=d, tournament=pl.get("tournament"),
            page=page, player=who, nationality=n,
            is_korean=int(n == "South Korea"), nat_known=int(bool(n)),
            placement=pl.get("placement"),
            tier=pl.get("liquipediatier") or tinfo.get(page, {}).get("liquipediatier")))

    if not rows:
        print("한국 대회 출전 기록 0건 — 조건 확인 필요")
        return 1
    with (OUT / "bw_korea_placements.csv").open("w", encoding="utf-8",
                                                newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    agg = collections.defaultdict(lambda: {"p": set(), "f": set(), "u": set(),
                                           "t": set()})
    for r in rows:
        if not r["year"].isdigit():
            continue
        v = agg[r["year"]]
        v["p"].add(r["player"])
        v["t"].add(r["tournament"])
        if not r["nat_known"]:
            v["u"].add(r["player"])
        elif not r["is_korean"]:
            v["f"].add(r["player"])

    print()
    print("{:>6}{:>8}{:>9}{:>10}{:>10}{:>9}".format(
        "연도", "대회", "출전자", "외국국적", "국적미상", "비율%"))
    summary = []
    for y in sorted(agg):
        v = agg[y]
        n = len(v["p"])
        pct = round(len(v["f"]) / n * 100, 1) if n else 0
        summary.append(dict(year=y, tournaments=len(v["t"]), players=n,
                            foreign=len(v["f"]), unknown=len(v["u"]),
                            foreign_pct=pct,
                            foreign_names=";".join(sorted(v["f"]))))
        print("{:>6}{:>8}{:>9}{:>10}{:>10}{:>9}".format(
            y, len(v["t"]), n, len(v["f"]), len(v["u"]), pct))
    with (OUT / "bw_korea_by_year.csv").open("w", encoding="utf-8",
                                             newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        w.writeheader()
        w.writerows(summary)
    if unknown:
        print("\n⚠️ 국적 미상 상위:", unknown.most_common(10))
    print("\n-> {}".format(OUT / "bw_korea_by_year.csv"))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("harvest").set_defaults(fn=cmd_harvest)
    sub.add_parser("build").set_defaults(fn=cmd_build)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
