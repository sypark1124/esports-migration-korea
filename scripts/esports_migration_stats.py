#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
esports_migration_stats.py — 인용 수치의 재현 스크립트

`esports_migration.py panel` 이 만든 panel_moves.csv 를 읽어
본문에 인용된 모든 수치를 다시 계산해 출력한다.

    python esports_migration_stats.py [DATA_DIR]

기본 DATA_DIR = ~/_research_data/esports_migration

⚠️ 출력 앞부분(정규화 전)은 **폐기된 수치**다. 국적 미상을 외국인으로 세면
   유입이 41, 확인분만 세면 10 이 되는데 둘 다 틀렸다. 확정값은 마지막 절
   「별칭 정규화 후 재분류」의 **13** 이다 — 미상 31건 중 27건이 실은 한국
   국적자의 귀환이었다. 앞부분은 그 대비를 보이기 위해 남겨 둔 것이지
   인용 대상이 아니다.

⚠️ 정규화 절은 실행 시점에 Leaguepedia 를 조회하므로 위키가 편집되면 값이
   달라질 수 있다. 고정된 값이 필요하면 `esports_migration_release.py` 가
   떠 둔 스냅샷(player_alias_snapshot.csv)을 쓸 것.
"""
import csv
import os
import sys
import json
import statistics
import collections
from pathlib import Path
from datetime import date

# 데이터 루트 — esports_migration.py 와 같은 규칙(env ESPORTS_DATA_DIR 로 덮기).
BASE = Path(os.environ.get("ESPORTS_DATA_DIR") or r"G:\내 드라이브\_research_data")
DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else BASE / "esports_migration"
LAST_OBS = date(2026, 7, 22)   # 패널 관측 종료일

# Windows 기본 콘솔(cp949)에서 한국어 출력이 죽지 않게.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def parse_date(s):
    try:
        y, m, d = map(int, s.split("-"))
        return date(y, m, d)
    except Exception:
        return None


def load_moves():
    rows = []
    with open(DATA / "panel_moves.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            rows.append(r)
    return rows


def load_jsonl(name):
    # 작업본은 raw/ 가 DATA 안에 있고, 배포본은 data/ 와 raw/ 가 형제다.
    for base in (DATA, DATA.parent):
        p = base / "raw" / f"{name}.jsonl"
        if p.exists():
            break
    else:
        raise FileNotFoundError(f"raw/{name}.jsonl 을 {DATA} 아래에서도 그 상위에서도 못 찾았다")
    recs = []
    with p.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                recs.append(json.loads(line))
    return recs


def stay_lengths(arrivals, by_player):
    """한국 도착 사건별 체류기간. (연수, 이탈관측여부, 원행) 튜플."""
    out = []
    for a in arrivals:
        t0 = parse_date(a["date"])
        departure = None
        for r in by_player[a["player"]]:
            t = parse_date(r["date"])
            if t and t > t0 and r["from_region"] == "Korea" and r["to_region"] != "Korea":
                departure = t
                break
        end = departure or LAST_OBS
        out.append(((end - t0).days / 365.25, departure is not None, a))
    return out


def main():
    rows = load_moves()
    by_player = collections.defaultdict(list)
    for r in rows:
        if parse_date(r["date"]):
            by_player[r["player"]].append(r)
    for p in by_player:
        by_player[p].sort(key=lambda x: x["date"])

    intl = [r for r in rows if r["is_intl_move"] == "1"]
    inbound = [r for r in intl if r["to_region"] == "Korea"]
    outbound = [r for r in intl if r["from_region"] == "Korea"]

    foreign_in = [r for r in inbound if r["is_korean"] != "1"]
    named_in = [r for r in foreign_in if r["country"].strip()]
    unknown_in = [r for r in foreign_in if not r["country"].strip()]
    korean_ret = [r for r in inbound if r["is_korean"] == "1"]
    korean_out = [r for r in outbound if r["is_korean"] == "1"]

    print("=" * 64)
    print("§3 규모")
    print("=" * 64)
    players = load_jsonl("players")
    teams = load_jsonl("teams")
    print(f"  선수 레코드 {len(players):,} / 고유 선수명 {len({p['Player'] for p in players}):,}")
    print(f"  팀 레코드   {len(teams):,} / 고유 팀명   {len({t['Name'] for t in teams}):,}")
    print(f"  이적사건 원자료 {len(load_jsonl('roster_changes')):,}")
    print(f"  팀 이동 사건 {len(rows):,} / 국제 이동 {len(intl):,}")

    print()
    print("=" * 64)
    print("§3 한국 유출입")
    print("=" * 64)
    print(f"  한국발 유출 {len(outbound)} (한국국적 {len(korean_out)})")
    print(f"  한국행 유입 {len(inbound)}  순이동 {len(inbound) - len(outbound):+d}")
    print(f"    ├ 한국인 귀환      {len(korean_ret)}")
    print(f"    ├ 외국인(국적확인) {len(named_in)}   <- 하한")
    print(f"    └ 국적 미상        {len(unknown_in)}   (확인+미상 = {len(foreign_in)} <- 상한)")
    print(f"  귀환률 {len(korean_ret)}/{len(korean_out)} = {100*len(korean_ret)/len(korean_out):.1f}%")
    print(f"  유출입비 (상한) {len(korean_out)/len(foreign_in):.1f}:1  (확인) {len(korean_out)/len(named_in):.1f}:1")

    print()
    print("  확인 10건 국적:", dict(collections.Counter(r["country"] for r in named_in)))
    print("  상한 41건 출발권역:", dict(collections.Counter(r["from_region"] for r in foreign_in)))
    print("  미상 31건 출발권역:", dict(collections.Counter(r["from_region"] for r in unknown_in)))

    print()
    print("=" * 64)
    print("§1·§3 체류기간 — 정착 봉쇄의 실증")
    print("=" * 64)
    for label, grp in [("확인 외국인", named_in), ("상한 포함", foreign_in)]:
        s = stay_lengths(grp, by_player)
        left = [x for x in s if x[1]]
        lv = [x[0] for x in left]
        print(f"  [{label}] n={len(s)}")
        print(f"    이탈 관측 {len(left)}건 ({100*len(left)/len(s):.0f}%) — 우측절단 {len(s)-len(left)}건")
        if lv:
            print(f"    체류기간(이탈 관측분) 중앙값 {statistics.median(lv):.2f}년 "
                  f"· 평균 {sum(lv)/len(lv):.2f}년 · 최장 {max(lv):.2f}년")
            print(f"    5년 초과 사례: {sum(1 for v in lv if v > 5)}건")

    print()
    print("=" * 64)
    print("§1 제도 시점 대조")
    print("=" * 64)
    pre = [r for r in foreign_in if int(r["year"]) <= 2020]
    post = [r for r in foreign_in if int(r["year"]) >= 2021]
    print(f"  프랜차이즈화(2021) 이전 2015-2020: {len(pre)}건 (연평균 {len(pre)/6:.2f})")
    print(f"  프랜차이즈화 이후   2021-2026: {len(post)}건 (연평균 {len(post)/5.5:.2f})")
    aca = [r for r in foreign_in if any(k in r["to_team"] for k in ("Academy", "Rookies", "Challengers"))]
    print(f"  아카데미·2군 팀 행: {len(aca)}건 ({100*len(aca)/len(foreign_in):.0f}%)")
    first = min(named_in, key=lambda r: r["date"])
    print(f"  확인 유입 최초 사례: {first['date']} ({first['country']} -> {first['to_team']})")

    print()
    print("  한국국적 유출 연도별:", dict(sorted(collections.Counter(r["year"] for r in korean_out).items())))

    print()
    print("=" * 64)
    print("별칭 정규화 후 재분류 (네트워크 필요)")
    print("=" * 64)
    try:
        normalize_inbound(foreign_in, unknown_in, korean_out, by_player)
    except Exception as exc:                                   # noqa: BLE001
        print(f"  건너뜀 — {exc}")
        print("  (오프라인이면 정규화 전 수치가 위에 그대로 남는다)")


def normalize_inbound(foreign_in, unknown_in, korean_out, by_player):
    """국적 미상 유입을 PlayerRedirects 로 정규화해 실제 외국인만 남긴다.

    2026-07-28 실측: 미상 31건 중 27건이 한국 국적자(귀환)였다.
    정규화 없이는 외국인 유입이 최대 4배 과대계상된다.
    """
    import importlib.util
    spec = importlib.util.spec_from_file_location("em", Path(__file__).with_name("esports_migration.py"))
    em = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(em)

    names = sorted({r["player"] for r in unknown_in})
    alias = {}
    for i in range(0, len(names), 20):
        where = " OR ".join("PlayerRedirects.AllName='%s'" % n.replace("'", "\\'") for n in names[i:i + 20])
        for r in em.fetch("PlayerRedirects", "AllName,OverviewPage", where=where, limit=500):
            alias[r["AllName"].lower()] = r["OverviewPage"]

    canon = sorted(set(alias.values()))
    country = {}
    for i in range(0, len(canon), 20):
        where = " OR ".join("Players.OverviewPage='%s'" % n.replace("'", "\\'") for n in canon[i:i + 20])
        for r in em.fetch("Players", "OverviewPage,Country", where=where, limit=500):
            country[r["OverviewPage"]] = r["Country"]

    def resolve(r):
        if r["country"].strip():
            return r["country"].strip()
        c = alias.get(r["player"].lower())
        return country.get(c, "") if c else ""

    foreign, returned, still = [], [], []
    for r in foreign_in:
        c = resolve(r)
        (returned if c == "South Korea" else foreign if c else still).append(r)

    print(f"  후보 {len(foreign_in)}건 → 실제 외국인 {len(foreign)} · 한국국적(귀환) {len(returned)} · 미상 {len(still)}")
    print(f"  국적: {dict(collections.Counter(resolve(r) for r in foreign))}")
    print(f"  출발권역: {dict(collections.Counter(r['from_region'] for r in foreign))}")
    print(f"  유출:유입 = {len(korean_out)/len(foreign):.1f}:1  (미상 포함 하한 {len(korean_out)/(len(foreign)+len(still)):.1f}:1)")
    print(f"  귀환 총계 = {236 + len(returned)}건 → 한국국적 유출의 {100*(236+len(returned))/len(korean_out):.1f}%")

    pre = [r for r in foreign if int(r["year"]) <= 2020]
    post = [r for r in foreign if int(r["year"]) >= 2021]
    print(f"  프랜차이즈화 전 2015-2020 {len(pre)}건(연 {len(pre)/6:.2f}) / 후 2021-2026 {len(post)}건(연 {len(post)/5.5:.2f})")
    aca = [r for r in foreign if any(k in r["to_team"] for k in ("Academy", "Rookies", "Challengers"))]
    print(f"  아카데미·2군행 {len(aca)}건")

    s = stay_lengths(foreign, by_player)
    lv = [x[0] for x in s if x[1]]
    print(f"  체류기간(이탈 관측 {len(lv)}건) 중앙값 {statistics.median(lv):.2f}년 "
          f"({statistics.median(lv)*12:.1f}개월) · 최장 {max(lv):.2f}년 · 5년 초과 {sum(1 for v in lv if v > 5)}건")


if __name__ == "__main__":
    main()
