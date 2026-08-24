#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""esports_migration_release.py — 공개 배포본(Zenodo) 빌더.

`esports_migration.py panel` 이 만든 작업본을 **배포 가능한 형태**로 굳힌다.
작업본과 배포본이 다른 이유는 셋이다.

  ① summary.json 이 폐기된 수치를 담고 있다.
     작업본은 별칭 정규화(2026-07-28) 이전 판본이라 외국인 유입을 41 로,
     귀환을 236 으로 센다. 확정값은 13 / 263 이다.

  ② 확정 수치를 담은 파일이 없다.
     정규화는 esports_migration_stats.py 가 실행 시점에 Leaguepedia
     PlayerRedirects 를 조회해 수행하고, 조회 결과를 저장하지 않는다.
     → 오프라인 재현 불가 + 위키가 편집되면 수치가 조용히 바뀐다.
     이 스크립트가 그 조회를 **타임스탬프와 함께 스냅샷으로 고정**한다.

  ③ 생년월일이 완전한 날짜로 들어 있다(85,869행 중 47,970행).
     공개 위키 출처이고 대상이 공인이지만, DOI 를 붙여 영구 배포하는 것은
     위키를 읽는 것과 다른 행위다. 이 연구가 쓰는 것은 이주 시점 연령이라
     연 단위로 충분하다(계획서 §4-①). → birthdate 를 birth_year 로 절단.

원본은 건드리지 않는다. 읽기만 하고 새 디렉터리에 쓴다.

    python esports_migration_release.py [--src DIR] [--out DIR] [--offline]

    --offline  네트워크 조회를 건너뛰고 기존 별칭 스냅샷을 재사용한다.
               스냅샷이 없으면 중단한다(정규화 없는 배포본은 만들지 않는다).

출력: %USERPROFILE%\\_research_data\\esports_migration_release\\
  data/panel_moves.csv            birth_year 절단본
  data/panel_player_year.csv      원본 그대로(생년월일 없음)
  data/player_alias_snapshot.csv  ★ 별칭 조회 스냅샷 + 조회 UTC
  data/korea_inbound_classified.csv ★ 후보 41건의 13/27/1 판정 전수
  data/summary.json               ★ 정규화 반영 재생성본
"""
from __future__ import annotations

import argparse
import collections
import csv
import importlib.util
import json
import os
import statistics
import sys
from datetime import date, datetime, timezone
from pathlib import Path

# 데이터 루트 — esports_migration.py 와 같은 규칙(env ESPORTS_DATA_DIR 로 덮기).
BASE = Path(os.environ.get("ESPORTS_DATA_DIR") or r"G:\내 드라이브\_research_data")
SRC = BASE / "esports_migration"
OUT = BASE / "esports_migration_release"

LAST_OBS = date(2026, 7, 22)      # 패널 관측 종료일 (우측 중도절단 기준점)
SOURCE_URL = "https://lol.fandom.com/wiki/Leaguepedia:Copyrights"
SOURCE_LICENSE = "CC BY-SA 3.0"

# Windows 기본 콘솔(cp949)에서 한국어 출력이 죽지 않게.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 정규화 이전 판본에서 쓰였다가 폐기된 수치. 배포본에 흔적을 남겨 둔다 —
# 구 수치를 인용한 문서가 이미 존재하므로(계획서 v4 등) 침묵보다 명시가 낫다.
RETRACTED = {
    "korea_inbound_foreign_nationals_upper_41": "국적 미상 31건을 전부 외국인으로 계상. 실제로는 27건이 한국 국적자(귀환)였다. → 13",
    "korea_inbound_foreign_nationals_lower_10": "별칭 미해소 상태의 하한. 정규화로 3건이 추가 확인됐다. → 13",
    "return_migration_236_56pct": "정규화 전 귀환 집계. → 263건 / 한국국적 유출의 62.6%",
    "outflow_inflow_ratio_10to1_42to1": "상·하한 범위. 정규화로 확정. → 약 30:1 (32.3:1, 미상 포함 하한 30.0:1)",
    "korea_outbound_annual_30_to_50": "전체 유출(491) 기준. 계획서가 인용하는 것은 한국 국적자 유출(420) 기준의 연 24~47건이다.",
    "franchising_inflow_decline_4.33_to_2.73": "41건 기준이라 한국인 귀환이 섞여 있었다. 실제 외국인만 보면 오히려 늘었으나(4→9) N=13이라 방향을 주장하지 않는다. 계획서에서 삭제됨.",
    "korea_china_corridor_155_world_3rd": "권역 간 이동 순위는 비교 가능하지 않다. EMEA·Americas 는 다국가 매크로 권역이고 Korea 는 단일 국가다. 코리도 건수 자체는 유효하나 '세계 3위'라는 서술은 폐기.",
}


def load_em():
    """수집기 모듈을 로드한다(fetch 재사용)."""
    spec = importlib.util.spec_from_file_location(
        "em", Path(__file__).with_name("esports_migration.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def parse_date(s):
    try:
        y, m, d = map(int, s.split("-"))
        return date(y, m, d)
    except Exception:
        return None


def read_moves(src: Path):
    with (src / "panel_moves.csv").open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def stay_lengths(arrivals, by_player):
    """한국 도착 사건별 체류기간 (연수, 이탈관측여부)."""
    out = []
    for a in arrivals:
        t0 = parse_date(a["date"])
        departure = None
        for r in by_player[a["player"]]:
            t = parse_date(r["date"])
            if t and t > t0 and r["from_region"] == "Korea" and r["to_region"] != "Korea":
                departure = t
                break
        out.append((((departure or LAST_OBS) - t0).days / 365.25, departure is not None))
    return out


# ── ① 별칭 스냅샷 ───────────────────────────────────────────────────────────

def build_alias_snapshot(unknown_names, out: Path):
    """PlayerRedirects 조회를 타임스탬프와 함께 고정한다."""
    em = load_em()
    fetched = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    alias = {}
    for i in range(0, len(unknown_names), 20):
        chunk = unknown_names[i:i + 20]
        where = " OR ".join(
            "PlayerRedirects.AllName='%s'" % n.replace("'", "\\'") for n in chunk)
        for r in em.fetch("PlayerRedirects", "AllName,OverviewPage", where=where, limit=500):
            alias[r["AllName"].lower()] = r["OverviewPage"]

    canon = sorted(set(alias.values()))
    country = {}
    for i in range(0, len(canon), 20):
        chunk = canon[i:i + 20]
        where = " OR ".join(
            "Players.OverviewPage='%s'" % n.replace("'", "\\'") for n in chunk)
        for r in em.fetch("Players", "OverviewPage,Country", where=where, limit=500):
            country[r["OverviewPage"]] = r["Country"] or ""

    rows = []
    for n in unknown_names:
        page = alias.get(n.lower(), "")
        rows.append({
            "query_name": n,
            "resolved_overview_page": page,
            "resolved_country": country.get(page, "") if page else "",
            "resolved": "1" if page and country.get(page) else "0",
            "fetched_utc": fetched,
            "source_table": "PlayerRedirects + Players",
        })

    write_csv(out / "player_alias_snapshot.csv", rows,
              ["query_name", "resolved_overview_page", "resolved_country",
               "resolved", "fetched_utc", "source_table"])
    n_ok = sum(1 for r in rows if r["resolved"] == "1")
    print(f"  [1] 별칭 스냅샷 {len(rows)}명 조회 → {n_ok}명 해소 · {fetched}")
    return {r["query_name"]: r["resolved_country"] for r in rows if r["resolved"] == "1"}, fetched


def load_alias_snapshot(out: Path):
    p = out / "player_alias_snapshot.csv"
    if not p.exists():
        sys.exit(f"[중단] --offline 인데 스냅샷이 없다: {p}\n"
                 "        정규화 없는 배포본은 만들지 않는다.")
    with p.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    fetched = rows[0]["fetched_utc"] if rows else ""
    print(f"  [1] 별칭 스냅샷 재사용 — {len(rows)}행 · {fetched}")
    return {r["query_name"]: r["resolved_country"] for r in rows if r["resolved"] == "1"}, fetched


# ── ② 유입 판정 전수 ────────────────────────────────────────────────────────

def classify_inbound(candidates, alias_country, out: Path):
    """한국행 유입 후보(비한국적 플래그)를 외국인/귀환/미상으로 판정한다."""
    rows, buckets = [], collections.defaultdict(list)
    for r in sorted(candidates, key=lambda x: x["date"]):
        raw = r["country"].strip()
        if raw:
            resolved, method = raw, "direct"
        else:
            resolved = alias_country.get(r["player"], "")
            method = "alias_redirect" if resolved else "unresolved"

        if resolved == "South Korea":
            cls = "returning_korean"
        elif resolved:
            cls = "foreign"
        else:
            cls = "unknown"
        buckets[cls].append(r)

        rows.append({
            "player": r["player"],
            "date": r["date"],
            "year": r["year"],
            "from_region": r["from_region"],
            "to_team": r["to_team"],
            "country_in_panel": raw,
            "resolved_country": resolved,
            "resolution_method": method,
            "classification": cls,
        })

    write_csv(out / "korea_inbound_classified.csv", rows,
              ["player", "date", "year", "from_region", "to_team",
               "country_in_panel", "resolved_country", "resolution_method",
               "classification"])
    print(f"  [2] 유입 판정 {len(rows)}건 → 외국인 {len(buckets['foreign'])} · "
          f"귀환 {len(buckets['returning_korean'])} · 미상 {len(buckets['unknown'])}")
    return buckets


# ── ③ summary 재생성 ───────────────────────────────────────────────────────

def build_summary(moves, buckets, by_player, fetched, out: Path):
    intl = [r for r in moves if r["is_intl_move"] == "1"]
    inbound = [r for r in intl if r["to_region"] == "Korea"]
    outbound = [r for r in intl if r["from_region"] == "Korea"]
    kr_out = [r for r in outbound if r["is_korean"] == "1"]
    kr_ret_flag = [r for r in inbound if r["is_korean"] == "1"]

    foreign = buckets["foreign"]
    returned = buckets["returning_korean"]
    unknown = buckets["unknown"]
    ret_total = len(kr_ret_flag) + len(returned)      # 236 + 27 = 263

    corridor = collections.Counter((r["from_region"], r["to_region"]) for r in intl)
    dest = collections.Counter(r["to_region"] for r in kr_out)

    stays = stay_lengths(foreign, by_player)
    observed = [v for v, left in stays if left]

    s = {
        "_meta": {
            "dataset": "Professional Esports International Migration Panel (League of Legends)",
            "observation_window": ["2009-10-01", LAST_OBS.isoformat()],
            "source": "Leaguepedia (lol.fandom.com), Special:CargoExport",
            "source_license": SOURCE_LICENSE,
            "source_license_url": SOURCE_URL,
            "distribution_license": "CC BY-SA 4.0",
            "alias_normalization_fetched_utc": fetched,
            "generated_by": "esports_migration_release.py",
            "note": ("모든 유입 수치는 별칭 정규화(PlayerRedirects) 적용 후 값이다. "
                     "정규화 전 값은 _retracted 를 참조."),
        },
        "scale": {
            "total_move_events": len(moves),
            "international_moves": len(intl),
            "korea_outbound_moves": len(outbound),
            "korea_inbound_moves": len(inbound),
            "korea_net": len(inbound) - len(outbound),
        },
        "korea_inbound_normalized": {
            "candidates_screened": len(foreign) + len(returned) + len(unknown),
            "foreign_nationals": len(foreign),
            "returning_koreans_recovered": len(returned),
            "still_unknown": len(unknown),
            "origin_regions": dict(collections.Counter(r["from_region"] for r in foreign)),
            "first_observed": min(r["date"] for r in foreign) if foreign else None,
            "academy_or_second_team": sum(
                1 for r in foreign
                if any(k in r["to_team"] for k in ("Academy", "Rookies", "Challengers"))),
        },
        "korea_outbound": {
            "korean_nationals": len(kr_out),
            "foreign_nationals": len(outbound) - len(kr_out),
            "by_year_korean_nationals": dict(
                sorted(collections.Counter(r["year"] for r in kr_out).items())),
            "destinations_korean_nationals": dict(dest.most_common()),
        },
        "return_migration": {
            "total": ret_total,
            "share_of_korean_outflow": round(100 * ret_total / len(kr_out), 1),
        },
        "outflow_inflow_ratio": {
            "korean_outbound_per_foreign_inbound": round(len(kr_out) / len(foreign), 1),
            "lower_bound_including_unknown": round(
                len(kr_out) / (len(foreign) + len(unknown)), 1),
        },
        "stay_duration_foreign_inbound": {
            "n": len(stays),
            "departures_observed": len(observed),
            "right_censored": len(stays) - len(observed),
            "median_years": round(statistics.median(observed), 2) if observed else None,
            "median_months": round(statistics.median(observed) * 12, 1) if observed else None,
            "max_years": round(max(observed), 2) if observed else None,
            "exceeding_5_years": sum(1 for v in observed if v > 5),
            "caveat": ("'5년 초과 0건'은 이탈이 관측된 사례에 한정한 진술이다. "
                       "우측 중도절단 보정(생존분석)은 미실시."),
        },
        "top_corridors": [
            {"from": a, "to": b, "n": n} for (a, b), n in corridor.most_common(15)
        ],
        "_corridor_caveat": (
            "권역 간 순위는 비교 가능하지 않다. EMEA·Americas·APAC 는 다국가 매크로 권역이고 "
            "Korea·China·Japan 은 단일 국가다."),
        "_retracted": RETRACTED,
    }
    (out / "summary.json").write_text(
        json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  [3] summary.json 재생성 — 외국인 유입 {len(foreign)} · 귀환 {ret_total} "
          f"({s['return_migration']['share_of_korean_outflow']}%) · "
          f"{s['outflow_inflow_ratio']['korean_outbound_per_foreign_inbound']}:1")
    return s


# ── ④ 생년월일 절단 ────────────────────────────────────────────────────────

def truncate_birthdate(moves, out: Path):
    """생년월일을 연도로 절단한다.

    이미 절단된 배포본을 다시 넣어도(오프라인 재빌드 검증) 값이 보존되도록
    멱등이어야 한다 — birthdate 가 없고 birth_year 만 있으면 그대로 통과시킨다.
    """
    fields = ["birth_year" if f == "birthdate" else f for f in moves[0].keys()]
    already = "birthdate" not in moves[0]

    rows, filled = [], 0
    for r in moves:
        r = dict(r)
        if already:
            year = (r.get("birth_year") or "").strip()
        else:
            bd = (r.pop("birthdate", "") or "").strip()
            year = bd[:4] if len(bd) >= 4 and bd[:4].isdigit() else ""
        r["birth_year"] = year if year.isdigit() and len(year) == 4 else ""
        if r["birth_year"]:
            filled += 1
        rows.append(r)

    write_csv(out / "panel_moves.csv", rows, fields)
    verb = "birth_year 유지(멱등)" if already else "birthdate → birth_year 절단"
    print(f"  [4] {verb} · {len(rows):,}행 중 {filled:,}행 보유")


def write_csv(path: Path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def copy_player_year(src: Path, out: Path):
    """선수×연도 패널은 생년월일이 없어 그대로 옮긴다(BOM만 제거)."""
    with (src / "panel_player_year.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    write_csv(out / "panel_player_year.csv", rows, list(rows[0].keys()))
    print(f"  [5] panel_player_year.csv {len(rows):,}행 (BOM 제거)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=SRC)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args()

    if not (a.src / "panel_moves.csv").exists():
        return print(f"[중단] {a.src / 'panel_moves.csv'} 없음") or 1

    data = a.out / "data"
    data.mkdir(parents=True, exist_ok=True)
    print(f"배포본 빌드 — {a.src}  →  {a.out}")

    moves = read_moves(a.src)
    by_player = collections.defaultdict(list)
    for r in moves:
        if parse_date(r["date"]):
            by_player[r["player"]].append(r)
    for p in by_player:
        by_player[p].sort(key=lambda x: x["date"])

    intl = [r for r in moves if r["is_intl_move"] == "1"]
    candidates = [r for r in intl if r["to_region"] == "Korea" and r["is_korean"] != "1"]
    unknown_names = sorted({r["player"] for r in candidates if not r["country"].strip()})

    alias_country, fetched = (load_alias_snapshot(data) if a.offline
                              else build_alias_snapshot(unknown_names, data))
    buckets = classify_inbound(candidates, alias_country, data)
    build_summary(moves, buckets, by_player, fetched, data)
    truncate_birthdate(moves, data)
    copy_player_year(a.src, data)

    print(f"\n완료 → {data}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
