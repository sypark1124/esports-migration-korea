#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""esports_roster_stock.py — 리그별·연도별 **로스터 재적(stock)** 을 짓는다.

왜 필요한가. 기존 패널(`esports_migration.py`)은 **이동 사건(flow)** 이다.
그런데 「쿼터가 채워지는가」는 flow 로 답할 수 없다 —

  · LCK 2.7.1.1 은 거주선수를 **국적 또는 영주권**으로 정의한다.
    영주권/legacy 로 거주 자격을 얻은 외국 국적자는 **유입 이동으로 잡히지
    않으면서 로스터에는 있다.**
  · 반대로 유입 이동 1건이 곧 한 시즌 재적을 뜻하지도 않는다.

그래서 **실제 출전 기록**(Leaguepedia `ScoreboardPlayers`)에서 재적을 짓는다.
등록이 아니라 출전이므로, 쿼터가 실제로 소진됐는지를 가장 가깝게 잰다.

  python esports_roster_stock.py harvest      # Cargo 수확 → raw
  python esports_roster_stock.py build        # 국적/거주 결합 → 집계

🔴 방법 주의 두 가지
  1. `Players.Residency` 는 **현재 시점 스냅샷**이다. 과거 시즌에 그대로
     적용하면 안 된다(한국인이 이후 NA 거주를 얻으면 지금은 'North America').
     → **연도별 분석의 기본 지표는 `Country`(국적)** 로 하고, Residency 는
       현재 스냅샷과 「국적≠거주」 논증에만 쓴다.
  2. 출전 기준이므로 **등록만 되고 출전 없는 선수는 빠진다.** 쿼터 소진의
     하한을 재는 셈이다. 이 방향의 편향을 결과에 반드시 명시할 것.
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

EXPORT = "https://lol.fandom.com/wiki/Special:CargoExport"
UA = "kb-esports-migration/0.2 (academic research; sypark1124@gmail.com)"
BASE = Path(os.environ.get("ESPORTS_DATA_DIR") or r"G:\내 드라이브\_research_data")
REL = BASE / "esports_migration_release"
OUT = BASE / "esports_roster_stock"
RAW = OUT / "raw"
PAGE = 2000
SLEEP = 0.6

# 대상 리그 — Tournaments.League 실측값
# 대상 리그 — Tournaments.League 실측값.
# 🔴 리그는 개명한다. 이름 하나만 넣으면 시계열이 조용히 끊긴다.
#    실측 사고: LCS/LEC 를 옛 이름만 넣어 2019년 이후 한국인 0명으로 나왔다
#    (실제로는 Impact·Ssumday·CoreJJ 등이 계속 뛰었다).
LEAGUES = {
    "LCK":     ["LoL Champions Korea"],
    "LCK_OGN": ["LoL The Champions"],
    "LCK_CL":  ["LCK Challengers League"],
    "CK":      ["Challengers Korea"],
    "LPL":     ["Tencent LoL Pro League"],
    "LDL":     ["LoL Development League"],
    # 유출(export) 재적 측정용 — 유입을 stock 으로 쟀으면 유출도 stock 으로.
    "LCS":     ["North America League Championship Series",      # 2013-2018
                "League of Legends Championship Series",         # 2019-2024, 2026-
                # 2025 북미는 LTA 로 개편됐고 LCS 라는 이름의 대회가 없다.
                # 이걸 빼면 2025 한국인 해외 재적이 0 으로 나온다(실측).
                "League of Legends Championship of The Americas North",
                "League of Legends Championship of The Americas"],
    "LEC":     ["Europe League Championship Series",             # 2013-2018
                "LoL EMEA Championship"],                        # 2019-
    "LJL":     ["LoL Japan League"],                             # 지역만 바뀜
    "VCS":     ["Vietnam Championship Series",
                "Vietnam Championship Series A"],
    "PCS":     ["Pacific Championship Series",
                "League of Legends Championship Pacific"],
    "CBLOL":   ["Circuit Brazilian League of Legends",
                "League of Legends Championship of The Americas South"],
    "TCL":     ["Turkish Championship League"],
}
ALL_NAMES = [n for v in LEAGUES.values() for n in v]
NAME2KEY = {n: k for k, v in LEAGUES.items() for n in v}
# 유출 집계 대상(= 한국 밖 리그)
FOREIGN = ["LPL", "LCS", "LEC", "LJL", "VCS", "PCS", "CBLOL", "TCL"]

INGAME = {"Top", "Jungle", "Mid", "Bot", "Support"}


def fetch(tables: str, fields: str, where: str = "", group_by: str = "",
          order: str = "", join_on: str = "", limit: int = PAGE,
          offset: int = 0, tries: int = 4) -> list[dict]:
    # ⚠️ 파라미터명은 반드시 **언더스코어**(join_on/group_by/order_by).
    #    공백형("join on")은 이 조합에서 요청 자체가 죽는다(실측 2026-08-24).
    p = {"tables": tables, "fields": fields, "format": "json",
         "limit": str(limit), "offset": str(offset)}
    if where:
        p["where"] = where
    if join_on:
        p["join_on"] = join_on
    if group_by:
        p["group_by"] = group_by
    if order:
        p["order_by"] = order
    url = EXPORT + "?" + urllib.parse.urlencode(p)
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            raw = urllib.request.urlopen(req, timeout=120).read()
            return json.loads(raw.decode("utf-8", "replace"))
        except (urllib.error.URLError, json.JSONDecodeError, TimeoutError) as e:
            if attempt == tries - 1:
                raise
            wait = 3 * (attempt + 1)
            print("    재시도 {}/{} ({}) — {}s".format(attempt + 1, tries, e, wait),
                  file=sys.stderr)
            time.sleep(wait)
    return []


def page_all(tables, fields, where="", group_by="", order="", join_on=""):
    rows, off = [], 0
    while True:
        got = fetch(tables, fields, where=where, group_by=group_by,
                    order=order, join_on=join_on, limit=PAGE, offset=off)
        rows += got
        if len(got) < PAGE:
            break
        off += PAGE
        print("      … {:,}행".format(len(rows)))
        time.sleep(SLEEP)
    return rows


def cmd_harvest(a) -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    quoted = ",".join("'" + n.replace("'", "''") + "'" for n in ALL_NAMES)

    print("① Tournaments")
    t = page_all("Tournaments",
                 "Name,OverviewPage,League,Year,DateStart,Region,Split",
                 where="League IN ({})".format(quoted),
                 order="DateStart")
    (RAW / "tournaments.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in t), encoding="utf-8")
    print("   {:,}개 대회".format(len(t)))

    # ② 출전 기록 — 선수×팀×대회 단위로 서버에서 집계해 받는다(행수 폭발 방지)
    print("② ScoreboardPlayers (선수×팀×대회 집계)")
    sp = page_all(
        "ScoreboardPlayers=SP,Tournaments=T",
        ("T.League=League,T.Year=Year,T.OverviewPage=Page,SP.Team=Team,"
         "SP.Link=Player,SP.Role=Role,COUNT(*)=Games"),
        where="T.League IN ({})".format(quoted),
        join_on="SP.OverviewPage=T.OverviewPage",
        group_by="T.League,T.Year,T.OverviewPage,SP.Team,SP.Link,SP.Role",
        order="T.Year,T.OverviewPage,SP.Team")
    (RAW / "scoreboard_players.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in sp), encoding="utf-8")
    print("   {:,}행 (선수-팀-대회)".format(len(sp)))
    return 0


def _s(v):
    if isinstance(v, list):
        return ",".join(str(x) for x in v if x)
    return "" if v is None else str(v)


def cmd_resolve(a) -> int:
    """국적 미상 선수를 Cargo 로 직접 조회해 확정한다.

    배포본 raw/players.jsonl 은 스냅샷이라 이후 생긴 선수·별칭이 빠진다.
    유입 분석에서 이미 겪은 함정과 같다 — **정규화 없이 세면 틀린다.**
    ① Players.ID 직접 조회 → ② 남으면 PlayerRedirects(AllName→OverviewPage)
    결과는 조회 UTC 와 함께 스냅샷으로 고정한다(오프라인 재현).
    """
    from datetime import datetime, timezone
    meta = set()
    with (REL / "raw" / "players.jsonl").open(encoding="utf-8") as f:
        for line in f:
            meta.add(_s(json.loads(line).get("Player")))
    need = set()
    with (RAW / "scoreboard_players.jsonl").open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            d = json.loads(line)
            if _s(d.get("Role")) not in INGAME:
                continue
            p = _s(d.get("Player"))
            if p and p not in meta:
                need.add(p)
    print("국적 미상 고유 선수 {:,}명".format(len(need)))

    def q_players(names, key="OverviewPage"):
        """🔑 조인 키는 **OverviewPage**(페이지명)다.
        ScoreboardPlayers.Link 는 'Bono (Kim Gi-beom)' 같은 페이지명을 주는데
        Players.ID 는 'Bono' 다. ID 로 조인하면 대량 미해소가 난다(실측 567명)."""
        got = {}
        names = list(names)
        for i in range(0, len(names), 60):
            chunk = names[i:i + 60]
            lst = ",".join("'" + n.replace("'", "''") + "'" for n in chunk)
            for r in fetch("Players", "ID,OverviewPage,Country,Residency",
                           where="{} IN ({})".format(key, lst), limit=PAGE):
                # ⚠️ Cargo 의 IN 은 대소문자를 무시한다. 'ZEKA (…)' 로 물으면
                #    'Zeka (…)' 가 돌아온다 → 키를 소문자로 정규화하지 않으면
                #    매칭이 조용히 샌다(실측: 871명 중 389명이 이 이유로 미해소).
                got[_s(r.get(key)).lower()] = (_s(r.get("Country")),
                                               _s(r.get("Residency")))
            time.sleep(SLEEP)
        return got

    found = q_players(need)                      # 키 = 소문자 페이지명
    found = {k: v for k, v in found.items() if k in {n.lower() for n in need}}
    n_direct = len(found)
    print("  ① Players.OverviewPage 조회 해소 {:,}명".format(n_direct))

    rest = sorted(n for n in need if n.lower() not in found)
    alias = {}
    if rest:
        for i in range(0, len(rest), 60):
            chunk = rest[i:i + 60]
            lst = ",".join("'" + n.replace("'", "''") + "'" for n in chunk)
            for r in fetch("PlayerRedirects", "AllName,OverviewPage",
                           where="AllName IN ({})".format(lst), limit=PAGE):
                alias[_s(r.get("AllName")).lower()] = _s(r.get("OverviewPage"))
            time.sleep(SLEEP)
        can = q_players(set(alias.values()))
        for al, ca in alias.items():
            if ca.lower() in can:
                found[al] = can[ca.lower()]
        print("  ② PlayerRedirects 해소 {:,}명".format(len(found) - n_direct))

    still = sorted(n for n in need if n.lower() not in found)
    print("  🔴 미해소 {:,}명: {}".format(len(still), still[:20]))

    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "player_resolution_snapshot.csv").open(
            "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["player", "country", "residency", "method",
                    "canonical", "fetched_utc"])
        now = datetime.now(timezone.utc).isoformat()
        for p in sorted(need):
            lp = p.lower()
            c, r_ = found.get(lp, ("", ""))
            w.writerow([p, c, r_,
                        ("unresolved" if lp not in found
                         else ("alias" if lp in alias else "direct")),
                        alias.get(lp, ""), now])
    print("-> {}".format(OUT / "player_resolution_snapshot.csv"))

    # ── 팀 지역 ────────────────────────────────────────────────────────────
    # teams.jsonl 스냅샷엔 DRX·DAMWON·Afreeca 등 42팀이 없다. 지역을 못 채우면
    # 「초청 외국 팀 제외」 필터가 **진짜 한국 팀까지 함께 버린다**(실측).
    treg = set()
    with (REL / "raw" / "teams.jsonl").open(encoding="utf-8") as f:
        for line in f:
            treg.add(_s(json.loads(line).get("Name")).lower())
    tneed = set()
    with (RAW / "scoreboard_players.jsonl").open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            d = json.loads(line)
            t = _s(d.get("Team"))
            if t and t.lower() not in treg:
                tneed.add(t)
    print("")
    print("지역 미상 팀 {:,}개".format(len(tneed)))
    def q_teams(names):
        """Teams 를 Name/OverviewPage 양쪽으로 조회. 키는 소문자 정규화."""
        got = {}
        nl = sorted(names)
        for i in range(0, len(nl), 60):
            lst = ",".join("'" + n.replace("'", "''") + "'" for n in nl[i:i + 60])
            for key in ("Name", "OverviewPage"):
                for r in fetch("Teams", "Name,OverviewPage,Region",
                               where="{} IN ({})".format(key, lst), limit=PAGE):
                    reg = _s(r.get("Region"))
                    for k in ("Name", "OverviewPage"):
                        nm = _s(r.get(k)).lower()
                        if nm and reg:
                            got.setdefault(nm, reg)
                time.sleep(SLEEP)
        return got

    tfound = q_teams(tneed)
    # 🔑 개명 팀은 Teams 에 옛 이름으로 없다. TeamRedirects 의 `_pageName` 이
    #    현재 팀 페이지를 준다(Afreeca Freecs→DN SOOPers, DRX→Kiwoom DRX,
    #    DAMWON Gaming→Dplus Kia). 이 단계를 빼면 한국 팀이 통째로 누락돼
    #    「초청 외국 팀 제외」 필터가 진짜 한국 팀을 버린다.
    trest = [t for t in tneed if t.lower() not in tfound]
    if trest:
        talias = {}
        for i in range(0, len(trest), 60):
            lst = ",".join("'" + n.replace("'", "''") + "'"
                           for n in trest[i:i + 60])
            for r in fetch("TeamRedirects", "AllName,_pageName=Page",
                           where="AllName IN ({})".format(lst), limit=PAGE):
                talias[_s(r.get("AllName")).lower()] = _s(r.get("Page"))
            time.sleep(SLEEP)
        tcan = q_teams(set(talias.values()))
        for al, ca in talias.items():
            if ca.lower() in tcan:
                tfound[al] = tcan[ca.lower()]
        print("  개명 해소 {:,}개".format(
            len([a for a in talias if a in tfound])))
    hit = [t for t in tneed if t.lower() in tfound]
    print("  해소 {:,}개 / 미해소 {:,}개: {}".format(
        len(hit), len(tneed) - len(hit),
        sorted(t for t in tneed if t.lower() not in tfound)[:12]))
    with (OUT / "team_region_snapshot.csv").open("w", encoding="utf-8",
                                                 newline="") as f:
        w = csv.writer(f)
        w.writerow(["team", "region", "fetched_utc"])
        now2 = datetime.now(timezone.utc).isoformat()
        for t in sorted(tneed):
            w.writerow([t, tfound.get(t.lower(), ""), now2])
    print("-> {}".format(OUT / "team_region_snapshot.csv"))
    return 0


def cmd_build(a) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    # 국적·거주 — 배포본 raw 재사용(오프라인)
    meta = {}
    with (REL / "raw" / "players.jsonl").open(encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            meta[_s(d.get("Player"))] = (_s(d.get("Country")),
                                         _s(d.get("Residency")))
    snap = OUT / "player_resolution_snapshot.csv"
    if snap.exists():
        n0 = 0
        with snap.open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r["country"]:
                    meta[r["player"]] = (r["country"], r["residency"])
                    n0 += 1
        print("별칭·직접조회 스냅샷으로 {:,}명 보강".format(n0))
    else:
        print("⚠️ 해소 스냅샷 없음 — `resolve` 를 먼저 돌릴 것")
    print("선수 메타 {:,}명".format(len(meta)))

    # 🔴 팀 국적 필터가 없으면 초청 대회를 오독한다.
    #    OGN 「LoL The Champions」 2012 는 외국 팀을 초청했다(팀 30개).
    #    리그 출전자만 세면 *외국 팀 소속 외국인*이 「한국 리그의 외국인」으로
    #    잡혀 2012 외국인 비율이 23.1% 로 나온다 — 전부 허수다.
    treg = {}
    with (REL / "raw" / "teams.jsonl").open(encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            treg[_s(d.get("Name")).lower()] = _s(d.get("Region"))
    tsnap = OUT / "team_region_snapshot.csv"
    if tsnap.exists():
        n1 = 0
        with tsnap.open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r["region"]:
                    treg[r["team"].lower()] = r["region"]
                    n1 += 1
        print("팀 지역 스냅샷으로 {:,}개 보강".format(n1))
    else:
        print("⚠️ 팀 지역 스냅샷 없음 — `resolve` 를 먼저 돌릴 것")

    rows = []
    with (RAW / "scoreboard_players.jsonl").open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    print("출전 집계 {:,}행".format(len(rows)))

    inv = NAME2KEY
    HOME = {"LCK": "South Korea", "LCK_OGN": "South Korea",
            "LCK_CL": "South Korea", "CK": "South Korea",
            "LPL": "China", "LDL": "China"}
    # 「초청 외국 팀 제외」용 홈 지역. 리그가 개명하면서 Region 라벨도 바뀌므로
    # (LJL: Japan→Asia Pacific, VCS: Vietnam→Asia Pacific) 후보를 복수로 둔다.
    HOMEREG = {"LCK": {"Korea"}, "LCK_OGN": {"Korea"}, "LCK_CL": {"Korea"},
               "CK": {"Korea"}, "LPL": {"China"}, "LDL": {"China"},
               "LCS": {"North America", "Americas"},
               "LEC": {"Europe", "EMEA"},
               "LJL": {"Japan", "Asia Pacific"},
               "VCS": {"Vietnam", "Asia Pacific", "SEA"},
               "PCS": {"Taiwan", "Hong Kong", "Asia Pacific", "SEA",
                       "Southeast Asia", "Oceania"},
               "CBLOL": {"Brazil", "Americas", "Latin America"},
               "TCL": {"Turkey"}}

    out, unknown = [], collections.Counter()
    for r in rows:
        role = _s(r.get("Role"))
        if role not in INGAME:
            continue
        lg = inv.get(_s(r.get("League")), _s(r.get("League")))
        p = _s(r.get("Player"))
        country, residency = meta.get(p, ("", ""))
        if not country:
            unknown[lg] += 1
        team = _s(r.get("Team"))
        treg_v = treg.get(team.lower(), "")
        out.append(dict(
            league=lg, year=r.get("Year"), page=_s(r.get("Page")),
            team=team, team_region=treg_v,
            team_is_home=int(treg_v in HOMEREG.get(lg, set())),
            player=p, role=role,
            games=int(r.get("Games") or 0),
            country=country, residency=residency,
            is_home=int(bool(country) and country == HOME.get(lg)),
            country_known=int(bool(country))))

    fields = list(out[0].keys())
    with (OUT / "roster_stock.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out)

    # 연도×리그 집계 — 고유 선수 기준
    agg = collections.defaultdict(lambda: {"players": set(), "foreign": set(),
                                           "unknown": set(), "teams": set()})
    for r in out:
        if not r["team_is_home"]:      # 초청 외국 팀 제외
            continue
        k = (r["league"], r["year"])
        a_ = agg[k]
        a_["players"].add(r["player"])
        a_["teams"].add(r["team"])
        if not r["country_known"]:
            a_["unknown"].add(r["player"])
        elif not r["is_home"]:
            a_["foreign"].add(r["player"])

    summary = []
    for (lg, yr), v in sorted(agg.items()):
        n = len(v["players"])
        summary.append(dict(
            league=lg, year=yr, teams=len(v["teams"]), players=n,
            foreign=len(v["foreign"]), unknown=len(v["unknown"]),
            foreign_share=round(len(v["foreign"]) / n * 100, 1) if n else None,
            foreign_names=";".join(sorted(v["foreign"]))))
    with (OUT / "roster_stock_by_year.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        w.writeheader()
        w.writerows(summary)

    print("\n{:<8}{:>6}{:>7}{:>9}{:>9}{:>9}{:>8}".format(
        "리그", "연도", "팀", "선수", "외국국적", "국적미상", "비율%"))
    for s in summary:
        if s["league"] not in ("LCK_OGN", "LCK", "LPL"):
            continue
        print("{:<8}{:>6}{:>7}{:>9}{:>9}{:>9}{:>8}".format(
            s["league"], s["year"], s["teams"], s["players"],
            s["foreign"], s["unknown"], s["foreign_share"]))
    if unknown:
        print("\n⚠️ 국적 미상(출전행 기준):", dict(unknown))
    print("\n-> {}".format(OUT / "roster_stock.csv"))
    print("-> {}".format(OUT / "roster_stock_by_year.csv"))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("harvest").set_defaults(fn=cmd_harvest)
    sub.add_parser("resolve").set_defaults(fn=cmd_resolve)
    sub.add_parser("build").set_defaults(fn=cmd_build)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
