#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""esports_migration_roles.py — 이동 사건에 Role 을 붙여 선수/비선수를 가른다.

배포본 v1.0.0 의 「외국인 유입 13건」에는 Role 구분이 없다. 03 노트가
「일부는 코치·감독일 수 있다(Role 필드 미확인)」로 남겨 둔 구멍이고,
실제로 열어 보면 13건 중 인게임 포지션은 3건뿐이다. 나머지는 스트리머와
코치·프런트다.

이 스크립트가 하는 일은 셋이다.

  (1) raw/roster_changes.jsonl 의 Role/RolesIngame 을 (Player, Date, Team)
      키로 panel_moves.csv 에 되붙인다.
  (2) 명시적 규칙으로 player / non-player 를 가른다(아래 is_player 참조).
  (3) 유입과 유출에 같은 규칙을 대칭으로 적용한다.
      비대칭 적용은 그 자체가 오류다 — 유입만 선수로 좁히고 유출은 전체를
      쓰면 비율이 과장된다.

    python esports_migration_roles.py [--src DIR] [--out DIR]

출력: data/roles_summary.json + data/korea_moves_roled.csv
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import sys
from pathlib import Path

BASE = Path(os.environ.get("ESPORTS_DATA_DIR") or r"G:\내 드라이브\_research_data")
SRC = BASE / "esports_migration_release"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 분류 규칙 --------------------------------------------------------------
# Leaguepedia 의 Role 은 자유 텍스트에 가깝지만(276,027행에 200종 이상),
# RolesIngame 은 통제 어휘다. 그래서 RolesIngame 을 1순위로 쓴다.
#
#   RolesIngame 에 인게임 포지션이 하나라도 있으면 선수.
#     - 'Head Coach/Support' 같은 겸직도 선수로 잡힌다(실제로 출전하므로).
#     - 'Substitute' 는 로스터 등재 선수이므로 포함한다.
#     - 'Broadcast Talent' 는 제외한다.
#   RolesIngame 이 비어 있으면 Role 이 포지션명일 때만 선수.
INGAME = {"Top", "Jungle", "Mid", "Bot", "Support", "Substitute"}
NOT_PLAYER_INGAME = {"Broadcast Talent"}

# 2군/아카데미 판별 - 팀명 규약. LCK CL/아카데미 팀은 예외 없이 아래를 단다.
TIER2_MARKERS = ("Academy", "Challengers", "Youth", "Rookies")


def _s(v):
    if isinstance(v, list):
        return ",".join(map(str, v))
    return str(v or "")


def is_player(role: str, roles_ingame: str) -> bool:
    ri = [x.strip() for x in roles_ingame.split(",") if x.strip()]
    if ri:
        return any(x in INGAME for x in ri if x not in NOT_PLAYER_INGAME)
    return role.strip() in INGAME


def is_tier2(team: str) -> bool:
    return any(m.lower() in (team or "").lower() for m in TIER2_MARKERS)


def build_role_map(src: Path):
    """(Player, YYYY-MM-DD, Team) -> (Role, RolesIngame) - Join 사건만."""
    role = {}
    with (src / "raw" / "roster_changes.jsonl").open(encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            if d.get("Direction") != "Join":
                continue
            ds = _s(d.get("Date Sort"))[:10]
            role[(_s(d.get("Player")), ds, _s(d.get("Team")))] = (
                _s(d.get("Role")), _s(d.get("RolesIngame")))
    return role


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(SRC))
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    src = Path(a.src)
    out = Path(a.out) if a.out else src / "data"

    role = build_role_map(src)
    print("role map: {:,} Join 사건".format(len(role)))

    with (src / "data" / "korea_inbound_classified.csv").open(encoding="utf-8-sig") as f:
        cls = {(r["player"], r["date"]): r["classification"]
               for r in csv.DictReader(f)}

    rows = []
    counts = collections.Counter()
    unmatched = collections.Counter()
    nonplayer_roles = collections.defaultdict(collections.Counter)

    with (src / "data" / "panel_moves.csv").open(encoding="utf-8-sig") as f:
        for x in csv.DictReader(f):
            if x["is_intl_move"] != "1":
                continue
            inbound = x["to_region"] == "Korea"
            outbound = x["from_region"] == "Korea"
            if not (inbound or outbound):
                continue
            direction = "inbound" if inbound else "outbound"
            rr = role.get((x["player"], x["date"], x["to_team"]))
            if rr is None:
                unmatched[direction] += 1
                continue
            lab = "player" if is_player(*rr) else "nonplayer"
            # 유입은 배포본 판정(foreign / returning_korean / unknown)을 따른다.
            # 유출은 패널의 is_korean 을 따른다.
            if inbound:
                who = cls.get((x["player"], x["date"]), "not_screened")
            else:
                who = "korean" if x["is_korean"] == "1" else "foreign_or_unknown"
            tier = "tier2" if is_tier2(x["to_team"]) else "tier1_or_other"
            counts[(direction, who, lab)] += 1
            if lab == "nonplayer":
                nonplayer_roles[(direction, who)][rr[0]] += 1
            rows.append(dict(
                direction=direction, player=x["player"], date=x["date"],
                year=x["year"], country=x["country"], who=who,
                from_region=x["from_region"], to_region=x["to_region"],
                from_team=x["from_team"], to_team=x["to_team"],
                role=rr[0], roles_ingame=rr[1], is_player=int(lab == "player"),
                team_tier=tier))

    kr_out_player = counts[("outbound", "korean", "player")]
    kr_out_non = counts[("outbound", "korean", "nonplayer")]
    fo_in_player = counts[("inbound", "foreign", "player")]
    fo_in_non = counts[("inbound", "foreign", "nonplayer")]
    ret_in_player = counts[("inbound", "returning_korean", "player")]
    ret_in_non = counts[("inbound", "returning_korean", "nonplayer")]
    inbound_players = [r for r in rows
                       if r["direction"] == "inbound" and r["who"] == "foreign"
                       and r["is_player"]]
    tier1 = [r for r in inbound_players if r["team_tier"] == "tier1_or_other"]

    summary = {
        "_meta": {
            "purpose": "배포본 v1.0.0 의 유입 13건에 Role 구분을 추가한다.",
            "player_rule": ("RolesIngame 에 인게임 포지션(Top/Jungle/Mid/Bot/"
                            "Support/Substitute)이 있으면 선수. 비어 있으면 "
                            "Role 이 포지션명일 때만 선수."),
            "symmetry": "유입/유출에 같은 규칙을 적용했다. 비대칭 적용은 비율을 과장한다.",
            "unmatched_join_events": dict(unmatched),
        },
        "korea_outbound_korean_nationals": {
            "player": kr_out_player, "nonplayer": kr_out_non,
            "total": kr_out_player + kr_out_non,
            "nonplayer_roles": dict(
                nonplayer_roles[("outbound", "korean")].most_common(15)),
        },
        "korea_inbound_foreign_nationals": {
            "player": fo_in_player, "nonplayer": fo_in_non,
            "total": fo_in_player + fo_in_non,
            "nonplayer_roles": dict(
                nonplayer_roles[("inbound", "foreign")].most_common(15)),
            "players": [{k: r[k] for k in
                         ("date", "player", "country", "to_team", "role", "team_tier")}
                        for r in sorted(inbound_players, key=lambda r: r["date"])],
            "players_tier2": sum(1 for r in inbound_players
                                 if r["team_tier"] == "tier2"),
            "players_tier1_or_other": len(tier1),
        },
        "korea_inbound_returning_koreans": {
            "player": ret_in_player, "nonplayer": ret_in_non,
        },
        "ratio_player_basis": {
            "korean_player_outflow_per_foreign_player_inflow":
                round(kr_out_player / fo_in_player, 1) if fo_in_player else None,
            "excluding_tier2":
                round(kr_out_player / len(tier1), 1) if tier1 else None,
        },
        "_supersedes": {
            "outflow_inflow_ratio_32.3to1": (
                "역할 미구분 수치. 유입 13건 중 10건이 스트리머/코치/프런트였고, "
                "유출 420건 중 86건도 비선수였다. 선수 기준으로 다시 세면 "
                "{}:{} 다.".format(kr_out_player, fo_in_player)),
        },
    }

    (out / "roles_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    fields = list(rows[0].keys())
    with (out / "korea_moves_roled.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("\n-> {}".format(out / "roles_summary.json"))
    print("-> {} ({:,}행)".format(out / "korea_moves_roled.csv", len(rows)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
