# esports-migration-korea

Data collection and analysis code for a study of **international labour migration in Korean
professional esports** — why Korean leagues export players in large numbers but import
almost none.

Single-authored academic research, non-commercial. Manuscript in preparation for a
KCI-indexed Korean journal.

---

## Data sources and attribution

This project uses data from several sources. **Each is credited below, next to what it provides.**

### Liquipedia — StarCraft: Brood War

Data from the **[Liquipedia StarCraft Brood War Wiki](https://liquipedia.net/starcraft)**,
retrieved via the **Liquipedia DB API v3**, licensed **[CC BY-SA 3.0](https://liquipedia.net/commons/Liquipedia:Copyrights)**.

Used by `scripts/bw_liquipedia.py` for tournament, player and placement records.

> This project accesses Liquipedia **only through the official LPDB API**.
> It does not scrape liquipedia.net. Please do not add scraping code to this repository.

### Leaguepedia — League of Legends

Data from **[Leaguepedia](https://lol.fandom.com/)** (Fandom), licensed
**[CC BY-SA 3.0](https://lol.fandom.com/wiki/Leaguepedia:Copyrights)**, retrieved via
`Special:CargoExport`.

Used by `scripts/esports_migration*.py` and `scripts/esports_roster_stock.py`
for roster changes, tournaments and scoreboard records.

A derived panel dataset is published openly:
**[doi:10.5281/zenodo.21815821](https://doi.org/10.5281/zenodo.21815821)** (CC BY-SA 4.0).

### Other sources

| Source | Used for | Script |
|---|---|---|
| Korean Wikipedia — K League foreign player lists (CC BY-SA) | football comparison (auxiliary only, see note) | `kleague_foreign.py` |
| Transfermarkt (public pages, slow polite fetching, cached) | league-level foreign shares | `tm_scrape.py` |
| Korea Creative Content Agency (KOCCA), *Esports Survey* | industry size, salaries, player counts | manual |
| CIES Football Observatory, *Monthly Report 100* | football expatriates by origin | manual |
| Korea Professional Football League (K League) | official registration figures | manual |

> **Note on the Wikipedia K League parser.** It undercounts foreign players by roughly 45%
> compared with the league's official registration figures. It is kept for historical
> nationality detail only. Do not use it for rates or denominators.

---

## Scripts

| Script | What it does |
|---|---|
| `bw_liquipedia.py` | Brood War: Liquipedia LPDB v3 harvest, then nationality composition of Korean domestic offline tournaments by year |
| `esports_migration.py` | Leaguepedia panel builder (players, teams, roster changes) |
| `esports_migration_release.py` | Freezes the panel into a citable release (alias snapshot, retracted figures kept) |
| `esports_migration_stats.py` | Recomputes every figure cited from the panel |
| `esports_migration_roles.py` | Splits roster moves into players and non-players, symmetrically on both directions |
| `esports_roster_stock.py` | Roster *stock* from actual match appearances across 12 leagues, with nationality and team-region resolution |
| `kleague_foreign.py` | Korean Wikipedia K League foreign player lists |
| `tm_scrape.py` | Transfermarkt league-season foreign shares, 8s delay, everything cached |

Usage is documented in each file's docstring.

## Running

Python 3.12, standard library only. No third-party dependencies.

API keys are read from machine-local files and are never stored in this repository:

```
~/.liquipedia_api.json    {"api_key": "..."}
~/.esports_api.json       {"esports_earnings_api_key": "...", "aligulac_api_key": "...", ...}
```

Output paths default to `%USERPROFILE%\_research_data` and can be overridden with the
`ESPORTS_DATA_DIR` environment variable.

## Method notes worth knowing before reusing this

These are mistakes that were made and corrected during development. Each one produced a
striking-looking number that was wrong.

1. **A league hosted in Korea is not the same as a Korean domestic league.** Early OGN
   Champions invited foreign teams, and WCG / IEF / ESWC were held in Korea. Counting
   "tournaments in Korea" put foreign participation at 19–23% in some years. All of it
   was international events.
2. **Leagues get renamed.** LCS, LEC and CBLOL each changed name at least once, and
   LJL and VCS kept their names while their region label changed. Keying on one name
   silently truncates the series, and the gap reads as a finding of zero.
3. **Team snapshots go stale.** A cached team table was missing 42 Korean teams, so a
   "Korean teams only" filter discarded real Korean teams along with the foreign ones.
   Renames resolve through `TeamRedirects` and `_pageName`.
4. **Filters must be symmetric.** Restricting inflow to competitive players while leaving
   outflow unfiltered inflates the ratio roughly threefold.
5. **Flow is not stock.** Transfer events cannot answer whether a roster slot is filled.
6. **Qualifier records are largely absent.** Most Korean offline preliminaries exist as
   pages with no participant list, so counts are lower bounds on entry attempts.

## License

Code: MIT (see `LICENSE`).

Data retrieved from Liquipedia and Leaguepedia remains under **CC BY-SA 3.0**, and any
redistribution of it must carry that license and attribution. Derived datasets published
from this project are released under **CC BY-SA 4.0**.

## Contact

Sinyoung Park — ORCID [0009-0006-9488-3626](https://orcid.org/0009-0006-9488-3626)
