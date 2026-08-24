#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""esports_migration.py — 프로 e스포츠 **국제 이주 패널** 구축기.

Leaguepedia(LoL Fandom) Cargo 를 긁어 "선수 × 이적사건 × 권역" 패널을 만든다.
배포본 빌드는 `esports_migration_release.py` 가 맡는다.

왜 이 데이터인가
  이주 노동 연구의 고질병은 이주자의 *생산성*을 직접 관측할 수 없다는 것이다.
  프로 e스포츠는 국적·거주권역·이적시점·경기단위 성과가 전량 공개된, 사실상
  유일한 완전관측 국제 노동시장이다. Kleven-Landais-Saez(2013, AER)가 축구
  이적시장으로 조세-이주 탄력성을 추정한 설계를 그대로 옮길 수 있고, 축구와
  달리 성과가 경기 단위로 관측된다.

  ⚠️ 단, Players.Residency 는 **현재 시점 스톡**이다. 이주 *플로우*는 반드시
  RosterChanges ⋈ Teams(Region) 로 구성해야 한다. 이 스크립트가 그 일을 한다.

접근 경로
  api.php?action=cargoquery 는 익명 레이트리밋에 즉시 걸린다(실측 2026-07-23).
  Special:CargoExport 는 같은 데이터를 깨끗한 JSON 배열로 준다 → 이쪽만 쓴다.

명령
  probe                      # 테이블별 행수·연도범위 — 데이터 실재 확인용
  pull [--table T] [--force] # 원천 테이블 캐시(JSONL). 기본: 전 테이블
  panel                      # 캐시 → 이주 이벤트 패널 CSV
  summary                    # 헤드라인 통계(제안서에 바로 쓰는 숫자)

출력: %USERPROFILE%\_research_data\esports_migration\
  raw/*.jsonl   원천 캐시(재개 가능)
  panel_moves.csv       선수별 국제 이동 이벤트(권역 변경만)
  panel_player_year.csv 선수×연도 패널
  summary.json          헤드라인 통계
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

EXPORT = "https://lol.fandom.com/wiki/Special:CargoExport"
UA = "kb-esports-migration/0.1 (academic research; sypark1124@gmail.com)"
# 데이터 루트. 2026-08-06 G: 로 이관 — 머신마다 다르니 env 로 덮을 수 있게 둔다.
# ⚠️ G: 는 Google Drive 다. 디하이드레이트된 파일은 WinError 3 으로 조용히 사라진 것처럼
#    보인다. 대량 작업 전에 탐색기로 해당 폴더를 한 번 열어 하이드레이트할 것.
BASE = Path(os.environ.get("ESPORTS_DATA_DIR") or r"G:\내 드라이브\_research_data")
OUT = BASE / "esports_migration"
RAW = OUT / "raw"
PAGE = 2000          # CargoExport 1회 최대 행수(실측 안전값)
SLEEP = 0.6          # 예의상 간격. 낮추지 말 것 — 차단당하면 전체가 막힌다.

# 원천 테이블 정의: (테이블, 필드, 정렬키)
TABLES = {
    "players": ("Players",
                "Player,Country,Residency,ResidencyFormer,Team,Role,Birthdate,IsRetired,IsPersonality",
                "Player"),
    "teams": ("Teams",
              "Name,Region,Location,IsDisbanded",
              "Name"),
    "roster_changes": ("RosterChanges",
                       "Date_Sort,Player,Team,Direction,Role,RolesIngame,Preload",
                       "Date_Sort"),
}


# ── HTTP ─────────────────────────────────────────────────────────────────────
def fetch(tables: str, fields: str, where: str = "", order: str = "",
          limit: int = PAGE, offset: int = 0, tries: int = 4) -> list[dict]:
    p = {"tables": tables, "fields": fields, "format": "json",
         "limit": str(limit), "offset": str(offset)}
    if where:
        p["where"] = where
    if order:
        p["order by"] = order
    url = EXPORT + "?" + urllib.parse.urlencode(p)
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            return json.loads(urllib.request.urlopen(req, timeout=90).read().decode("utf-8", "replace"))
        except (urllib.error.URLError, json.JSONDecodeError, TimeoutError) as e:
            if attempt == tries - 1:
                raise
            wait = 3 * (attempt + 1)
            print(f"    재시도 {attempt+1}/{tries} ({e}) — {wait}s 대기", file=sys.stderr)
            time.sleep(wait)
    return []


def count(tables: str, where: str = "") -> int:
    r = fetch(tables, "COUNT(*)=n", where=where, limit=1)
    return int(r[0]["n"]) if r else 0


# ── probe ────────────────────────────────────────────────────────────────────
def cmd_probe(a) -> None:
    print("Leaguepedia Cargo 실재 확인\n")
    for key, (tbl, _f, _o) in TABLES.items():
        n = count(tbl)
        print(f"  {tbl:<16} {n:>9,} 행")
        time.sleep(SLEEP)
    r = fetch("RosterChanges", "MIN(Date_Sort)=mn,MAX(Date_Sort)=mx", limit=1)
    print(f"\n  이적사건 기간: {r[0]['mn'][:10]} ~ {r[0]['mx'][:10]}")
    print("\n  스톡(현재시점) 대조:")
    for w, label in [("Country='South Korea'", "한국국적 전체"),
                     ("Country='South Korea' AND Residency<>'Korea'", "한국국적·해외거주"),
                     ("Residency='Korea' AND Country<>'South Korea'", "외국국적·한국거주")]:
        print(f"    {label:<18} {count('Players', w):>6,}")
        time.sleep(SLEEP)


# ── pull ─────────────────────────────────────────────────────────────────────
def pull_table(key: str, force: bool = False) -> Path:
    tbl, fields, order = TABLES[key]
    dest = RAW / f"{key}.jsonl"
    if dest.exists() and not force:
        print(f"  [skip] {key} — 캐시 존재({sum(1 for _ in dest.open(encoding='utf-8')):,}행). --force 로 재수집")
        return dest
    RAW.mkdir(parents=True, exist_ok=True)
    total = count(tbl)
    print(f"  [{key}] {tbl} 총 {total:,}행 수집 시작")
    tmp = dest.with_suffix(".jsonl.part")
    got = 0
    with tmp.open("w", encoding="utf-8") as f:
        offset = 0
        while offset < total:
            rows = fetch(tbl, fields, order=order, limit=PAGE, offset=offset)
            if not rows:
                break
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
            got += len(rows)
            offset += PAGE
            print(f"    {got:,}/{total:,}", end="\r", flush=True)
            time.sleep(SLEEP)
    tmp.replace(dest)
    print(f"    {got:,}행 저장 → {dest}          ")
    return dest


def cmd_pull(a) -> None:
    keys = [a.table] if a.table else list(TABLES)
    for k in keys:
        pull_table(k, force=a.force)


# ── panel ────────────────────────────────────────────────────────────────────
def load(key: str) -> list[dict]:
    p = RAW / f"{key}.jsonl"
    if not p.exists():
        sys.exit(f"[중단] 캐시 없음: {p} — 먼저 `pull` 을 돌리세요.")
    return [json.loads(l) for l in p.open(encoding="utf-8") if l.strip()]


def norm(v):
    """Cargo 는 필드명 언더스코어를 공백으로 돌려준다. 빈문자→None."""
    return v if (v is not None and v != "") else None


# 🔴 권역 정규화 — 이 매핑이 없으면 분석 전체가 무효다.
# Riot 은 리그 권역명을 여러 차례 바꿨다(Europe→EMEA 2023, NA/LAT/BR→Americas 2025 등).
# 원자료를 그대로 쓰면 '명칭 변경'이 '국제 이동'으로 잡혀, 상위 이동경로가
# Europe→EMEA, Latin America→Americas 같은 유령으로 뒤덮인다(실측 확인).
# 매크로 권역으로 접어 유령을 제거한다. 대가로 권역 내부 이동(예: NA↔BR)은 소실되지만,
# 이 연구의 질문은 '한국의 유출입'이므로 허용 가능한 손실이다.
MACRO = {
    "Korea": "Korea",
    "China": "China",
    "Japan": "Japan",
    "Europe": "EMEA", "EMEA": "EMEA", "Turkey": "EMEA", "CIS": "EMEA",
    "Russia": "EMEA", "Commonwealth of Independent States": "EMEA",
    "North America": "Americas", "Latin America": "Americas",
    "Latin America North": "Americas", "Latin America South": "Americas",
    "Brazil": "Americas", "Americas": "Americas",
    "Oceania": "APAC", "Southeast Asia": "APAC", "Asia Pacific": "APAC",
    "Vietnam": "APAC", "Taiwan": "APAC", "Hong Kong": "APAC", "Macau": "APAC",
    "PCS": "APAC", "Singapore": "APAC", "Malaysia": "APAC", "Thailand": "APAC",
    "Philippines": "APAC", "Indonesia": "APAC",
    # 리그 약칭(실측으로 발견 — 이게 빠지면 'Other' 가 3위 권역이 된다)
    "SEA": "APAC", "LMS": "APAC",              # LMS = 대만·홍콩·마카오 구 리그
    "LAN": "Americas", "LAS": "Americas",      # 라틴아메리카 북/남
    "MENA": "EMEA", "Africa": "EMEA",
    "International": None,                     # 권역 아님 → 이동 계산에서 제외
}


def macro(region):
    """원 권역 → 매크로 권역.

    None 반환은 두 경우 모두: (a) 권역 미상, (b) 'International' 처럼 권역이 아닌 값.
    두 경우 다 직전 권역을 유지하고 이동으로 세지 않는다 — 유령 이동을 만드느니 누락이 낫다.
    """
    if not region:
        return None
    return MACRO.get(region, "Other")


def cmd_panel(a) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    players = {p["Player"]: p for p in load("players") if p.get("Player")}
    team_region = {t["Name"]: norm(t.get("Region")) for t in load("teams") if t.get("Name")}
    changes = load("roster_changes")

    # 이적사건을 선수별 시계열로 — Join 만 쓴다(Leave 는 짝이 안 맞는 경우가 많다)
    joins = defaultdict(list)
    for c in changes:
        pl, tm = c.get("Player"), c.get("Team")
        dt = c.get("Date Sort") or c.get("Date_Sort")
        if not (pl and tm and dt) or c.get("Direction") != "Join":
            continue
        joins[pl].append((dt[:10], tm, team_region.get(tm)))

    moves_path = OUT / "panel_moves.csv"
    py_path = OUT / "panel_player_year.csv"
    n_moves = 0
    player_year: dict[tuple, dict] = {}

    with moves_path.open("w", encoding="utf-8-sig", newline="") as fm:
        wm = csv.writer(fm)
        wm.writerow(["player", "country", "is_korean", "birthdate", "is_retired",
                     "date", "year", "from_region", "to_region",
                     "from_region_raw", "to_region_raw",
                     "from_team", "to_team", "is_intl_move", "is_return_home"])
        for pl, evs in joins.items():
            evs.sort(key=lambda e: (str(e[0]), str(e[1])))
            meta = players.get(pl, {})
            country = norm(meta.get("Country"))
            is_kr = int(country == "South Korea")
            prev_raw, prev_mac, prev_team = None, None, None
            for date, tm, raw in evs:
                year = int(str(date)[:4])
                mac = macro(raw)
                # 매크로 권역 기준 이동만 국제이동으로 센다(명칭변경 유령 제거).
                intl = int(bool(prev_mac and mac and prev_mac != mac))
                ret = int(bool(intl and is_kr and mac == "Korea"))
                if prev_mac is not None:
                    wm.writerow([pl, country, is_kr, norm(meta.get("Birthdate")),
                                 meta.get("IsRetired"), date, year,
                                 prev_mac, mac, prev_raw, raw,
                                 prev_team, tm, intl, ret])
                    n_moves += intl
                key = (str(pl), year)
                rec = player_year.setdefault(key, {
                    "player": pl, "year": year, "country": country,
                    "region_end": mac, "n_joins": 0, "n_intl_moves": 0,
                })
                rec["n_joins"] += 1
                rec["n_intl_moves"] += intl
                rec["region_end"] = mac or rec["region_end"]
                prev_raw, prev_mac, prev_team = (raw or prev_raw), (mac or prev_mac), tm

    with py_path.open("w", encoding="utf-8-sig", newline="") as fp:
        w = csv.DictWriter(fp, fieldnames=["player", "year", "country", "region_end",
                                           "n_joins", "n_intl_moves"])
        w.writeheader()
        for rec in sorted(player_year.values(), key=lambda r: (r["year"], str(r["player"]))):
            w.writerow(rec)

    print(f"  선수 {len(players):,}명 / 팀 {len(team_region):,}개 / Join 사건 {sum(len(v) for v in joins.values()):,}건")
    print(f"  국제 이동(권역변경) {n_moves:,}건 → {moves_path}")
    print(f"  선수×연도 {len(player_year):,}행 → {py_path}")


# ── summary ──────────────────────────────────────────────────────────────────
def cmd_summary(a) -> None:
    mp = OUT / "panel_moves.csv"
    if not mp.exists():
        sys.exit(f"[중단] {mp} 없음 — 먼저 `panel` 을 돌리세요.")
    rows = list(csv.DictReader(mp.open(encoding="utf-8-sig")))
    intl = [r for r in rows if r["is_intl_move"] == "1"]

    by_year_out = defaultdict(int)   # 한국발 유출
    by_year_in = defaultdict(int)    # 한국행 유입
    corridor = defaultdict(int)
    kr_out, kr_in = 0, 0
    # 🔑 핵심 분해: 한국행 유입이 '외국인 유입'인지 '한국인 귀환'인지.
    in_foreign, in_return = 0, 0
    out_korean, out_foreign = 0, 0
    dest = defaultdict(int)          # 한국국적 선수의 행선지
    for r in intl:
        y = int(r["year"])
        kr_nat = r.get("is_korean") == "1"
        corridor[(r["from_region"], r["to_region"])] += 1
        if r["from_region"] == "Korea":
            by_year_out[y] += 1
            kr_out += 1
            if kr_nat:
                out_korean += 1
                dest[r["to_region"]] += 1
            else:
                out_foreign += 1
        if r["to_region"] == "Korea":
            by_year_in[y] += 1
            kr_in += 1
            in_return += 1 if kr_nat else 0
            in_foreign += 0 if kr_nat else 1

    s = {
        "_warning": ("정규화 이전 집계다. 'korea_inbound_foreign_nationals' 는 국적 미상을 "
                     "전부 외국인으로 세므로 실제의 3배다(41 vs 13). 확정 수치는 "
                     "esports_migration_release.py 가 만드는 summary.json 을 쓸 것."),
        "total_move_events": len(rows),
        "international_moves": len(intl),
        "korea_outbound_moves": kr_out,
        "korea_inbound_moves": kr_in,
        "korea_net": kr_in - kr_out,
        "korea_inbound_foreign_nationals": in_foreign,
        "korea_inbound_returning_koreans": in_return,
        "korea_outbound_korean_nationals": out_korean,
        "korea_outbound_foreign_nationals": out_foreign,
        "korean_destinations": dict(sorted(dest.items(), key=lambda x: -x[1])),
        "top_corridors": [{"from": k[0], "to": k[1], "n": v}
                          for k, v in sorted(corridor.items(), key=lambda x: -x[1])[:15]],
        "korea_outbound_by_year": dict(sorted(by_year_out.items())),
        "korea_inbound_by_year": dict(sorted(by_year_in.items())),
    }
    # 🔴 summary.json 을 쓰지 않는다. 그 이름은 정규화가 끝난 확정본의 자리다.
    #    여기 결과는 국적 미상을 전부 외국인으로 세는 미정규화 집계라,
    #    같은 파일명으로 떨구면 확정본을 조용히 덮어쓰게 된다(2026-08-06 실제 발생).
    (OUT / "summary_raw.json").write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"  전체 이동사건 {s['total_move_events']:,} / 국제이동 {s['international_moves']:,}")
    print(f"  한국 유출 {kr_out:,} · 유입 {kr_in:,} · 순 {s['korea_net']:+,}")
    print(f"\n  🔑 한국행 유입 {kr_in:,} 의 분해:")
    print(f"      외국국적 유입   {in_foreign:>5,}")
    print(f"      한국인 귀환     {in_return:>5,}")
    print(f"  🔑 한국발 유출 {kr_out:,} 의 분해:")
    print(f"      한국국적 유출   {out_korean:>5,}")
    print(f"      외국국적 이탈   {out_foreign:>5,}")
    print("\n  한국국적 선수 행선지:")
    for k, v in list(s["korean_destinations"].items())[:8]:
        print(f"    {str(k):<12} {v:>5,}")
    print("\n  최대 이동경로 Top10:")
    for c in s["top_corridors"][:10]:
        print(f"    {str(c['from']):<12} → {str(c['to']):<12} {c['n']:>6,}")
    print("\n  한국발 유출 추이:")
    for y, n in s["korea_outbound_by_year"].items():
        print(f"    {y}  {'█' * min(n // 2, 60)} {n}")
    print(f"\n  → {OUT / 'summary_raw.json'}")
    print("  ⚠️ 정규화 이전 집계다. 위 '외국국적 유입'은 국적 미상을 전부 외국인으로")
    print("     센 값이라 실제의 3배다(41 vs 13). 확정본은 esports_migration_release.py.")


def main() -> int:
    ap = argparse.ArgumentParser(description="프로 e스포츠 국제 이주 패널 구축(Leaguepedia)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("probe").set_defaults(fn=cmd_probe)
    p = sub.add_parser("pull"); p.add_argument("--table", choices=list(TABLES)); p.add_argument("--force", action="store_true"); p.set_defaults(fn=cmd_pull)
    sub.add_parser("panel").set_defaults(fn=cmd_panel)
    sub.add_parser("summary").set_defaults(fn=cmd_summary)
    a = ap.parse_args()
    return a.fn(a) or 0


if __name__ == "__main__":
    sys.exit(main())
