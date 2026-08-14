# Phase 2 — the platform phase

**Ratified 2026-08-13** (orchestrated grill: data-platform · webapp · llm-rag ·
research · agile-coach; every figure below live-probed or cited). Supersedes the
2026-08-12 "five doors" draft, which is preserved as the *conditions* half of
this document — the doors were right about what makes work worth starting; this
version says which ones the owner chose and why.

Decisions: **D-76…D-85** in [`VISION_SPECS.md`](VISION_SPECS.md).

> **Phase 2 is a PLATFORM phase, not a scale phase.** Everything the owner asked
> for — a datamart he can explore in Power BI, an ERD, a data dictionary, SLAs,
> control over the models and the data, a cleaner product — is reachable
> **without MPD, without a repo split, and without a million tracks.**

---

## Where Phase 1 ended

| | |
|---|---|
| Corpus | ~1,900 analysed tracks · ~900 artists · 83 features each |
| Surfaces | library · song · 83-feature drill-down · artists · artist deep-dive · explore · analytics · eras · chat · how-it-works · MCP server |
| Warehouse | staging → cleansed → modeled → 16 marts, **two fact grains** |
| Gates | ~1,000 tests · 26 data-quality flags · route × persona matrix · docs whose numbers are generated |
| Models | clustering (null-tested, real but weak) · similarity (evaluated, whitening shipped) |
| Deploy | one click, with a `Code STALE` line that cannot lie |

---

## The measured ceilings this phase is built around

Live-probed 2026-08-13 unless cited. These are the numbers that reshaped the
owner's proposal.

| Quantity | Measured | At 1M tracks |
|---|---|---|
| Extraction, p50 (journal #69, n=1,879) | 14.7 s/track | **170 days continuous** · 2.8 yr at 4 h/day |
| `data/` footprint | 502.9 KB/track | ~492 GB · **5.76 TB** YouTube egress |
| `all_features()` | 1.32 s, 10,956 B/track | **11 GB RAM · 11.2 min per call** |
| Mart rebuild | 1.96 ms/track | 32.7 min |
| Similarity (`math.dist` scan) | 7.7 ms | **~4 s per query** |
| LLM playlist classify (gemma4:e4b, 66-track) | 354/hr | **118 days of GPU** |

> **The serving ceiling is ~15k tracks** — 7.8× headroom, not 523×. Any corpus
> target above it contains an uncosted re-platform.

---

## The ratified sequence

**S0 → S1 → S2 → S3 → S4 → S5 → S6 → S7.** ~11 sessions. S0 blocks everything.

### S0 — Stop the leak *(1 session, BLOCKING)*

`privacy.html:19` promises "never written to a database"; every authed
`/dashboard` load persists 150 track and artist names into the shared corpus
(`app.py:359-360`, `:456`), and both `/library` and `/queue` are public — the
latter with a 30-second auto-refresh rendering names in worker FIFO order.

| | |
|---|---|
| Build | `corpus_source` on the **metadata** writers (`track_meta`, `playlist_tracks`, `extraction_jobs`); public surfaces render owner rows only; aggregates keep the full population |
| Copy | rewrite `privacy.html` to be **true** and **derived** (TTL from `config`, retention from the constant, an explicit "what a login writes" paragraph); fix `index.html:72`; decide `/queue` — gate it or de-name it |
| Tripwire | seed a pilot-user session, run a stubbed dashboard build, assert an **anon** `GET /library`, `/artists`, `/queue` contains none of their names |
| Owner gate | does a pilot user's audio still get extracted into the shared feature store (song-keyed features genuinely are not personal) while only *metadata* is scoped? |

### S1 — The contract *(1.5 sessions)*

`contracts/warehouse.yml` — per table: grain in words, primary key (composite
supported), owner, refreshed_by. Per relationship: cardinality and
`enforced: true|false` **with a required `reason` when false**. Per column:
description, unit, direction, caveat.

One generator emits three artifacts: `docs/DATA_DICTIONARY.md`, a Mermaid ERD,
and the DuckDB DDL. Column descriptions are **~40% already built** (83 raw
features + 15 catalog + 93 gold columns). What is missing is table-level
metadata and declared relationships.

**New audit flag #27 — `CONTRACT_DRIFT`:** fails when the contract disagrees
with the Parquet on disk, *including* asserting each `enforced: false`
relationship is **still** orphaned for its stated reason. The day
`duplicate_flags.duplicate_id` becomes resolvable, you learn it is a population
change, not a fix.

### S2 — The BI serving layer *(1.5 sessions)*

`scripts/export_bi.py` → `data/bi/vercillo.duckdb` from the same Parquet marts,
reusing the DuckDB-over-Parquet pattern already in `warehouse_agent.py:140-167`.
**ADR-007** written so the ADR-006 extension is explicit rather than assumed.

Ship a `.pbit` template with relationships **and grain-safe measures**
pre-declared — nobody should be able to drag a raw `loudness_db` across the
3.94 dB fan trap between the track and section grains.

### S3 — Reliability + SLOs *(2 sessions)*

`/reliability`: **89.0% extraction success** (2,003/2,251), failure-by-cause,
matcher-confidence distribution, and the 248-job dead-letter view — the single
most credible thing a platform candidate can put on screen.

Plus the SLO plumbing: `built_at_utc` + `built_by_commit` in `_write_atomic`
(today **1 of 16 marts** carries a build stamp), a forward-only `started_at` on
`extraction_jobs` (the latency metric available today is wrong by **64×**), a
`MART_STALE` age-based flag (current checks are *agreement*-based, so two planes
can agree while both are a month old), and a test asserting the byte-identical
gold rebuild that currently holds unasserted.

### S4 — `/platform`, read-only *(1.5 sessions)*

Everything below is **data the repo already writes and nothing reads**: worker
heartbeat + queue health, mart inventory + freshness, the model registry from
`cluster_models` (including trained-but-not-promoted), the dead-letter queue,
provenance coverage, `chat_log` observability, and the **eval results** —
`evalset.py`, `clustereval.py`, `injectionset.py` have no consumer anywhere in
the app.

**Security, non-negotiable:** slice is 100% read-only; gate with `_is_owner`
**before** any existence check (a 404-on-unknown / 303-on-unauthorized split is
an enumeration oracle); **no `app.mount()`** — a mount is invisible to
`APIRoute` enumeration and would leave gate coverage green over an ungated
console; `markupsafe.escape` inside every `|safe` builder, since the dead-letter
panel renders yt-dlp output; absent-safe empty states, never a 500. Fix
`_is_owner`'s silent-redirect-on-Spotify-outage first, or the console is dark
during the incident it exists to diagnose.

### S5 — Label supply *(1 session)*

Bulk curated-playlist import by URL with the library-dump filter, then **re-run
the harness and report the delta on the 93-seed obscure stratum.**

**Do not skip the re-run.** The reason to import playlists is to find out
whether more labels change the answer; if they do not, feature work must not
follow.

### S6 — Copy scrub + freshness stamps *(1.5 sessions)*

One stated rule: **keep sentences about the data's limits; cut sentences about
the project's construction.**

Plus `src/webapp/freshness.py` — `stamp(kind, artifact)`, one function per
clock, rendered through a single `_macros.html` macro. **Per-builder, never a
Jinja global**: there are four different clocks (fetch, extraction, mart build,
model promote) and a single site-wide "as of" would be a lie for three of them.
A stamp not derived from the artifact it describes is a new drift source.

Tripwire: every route rendering a corpus-derived number must render the `asof`
marker.

### S7 — The harness repo *(1–2 sessions)*

`vercillo_analytics` — the session loop, decision log, journal, quality ledger,
shared tools and orchestration YAML. **No data.** The one third of the proposed
split that survives, and the most transferable artifact here.

---

## What is NOT in Phase 2, and why

| Not doing | Reason |
|---|---|
| MPD intake | Licence verified **three times**; owner's approval document not yet read (D-78). Off the critical path until the clause can be quoted. Also US-only, EU-excluded, frozen Nov-2017 — a coverage argument no licence can cure |
| The 1M-track gate | D-77 — 170 days of CPU / 118 days of GPU, and it does not unblock what it gates (constraint is label supply) |
| Private `audio_data_mart` repo | D-82 — uncommittable at ~8,800 tracks, breaks two guard tests **open**, and the repo is already public |
| LLM playlist classification | D-84 — loses to a free baseline exactly where it matters, and inverts the derive-canonical-names invariant |
| An availability SLO | D-83 — incoherent on a deliberately on-demand host |
| Power BI service publishing | Needs Pro, and egresses personal listening data to a cloud tenant. Desktop-local keeps the whole value |
| Global artist/song name scrub | D-79 — inventoried route by route; leaves a statistics demo and deletes the provenance artifact |
| Deleting the engineering record | D-80 — the roadmap's own most-transferable asset; promote it (E2) instead |
| Phase 5 AcousticBrainz · threaded acquisition · re-adding FAISS | D-75 / D-74 / `DELETIONS.md`, unchanged |

---

## Still open — the owner's to answer

1. **The approval document.** Which of the four programs, and can the grant
   clause be quoted? Until then: download-access-only. *(D-78)*
2. **Pilot-user audio.** Does a pilot user's audio still enter the shared
   feature store while only metadata is scoped? *(S0's owner gate)*
3. **Primary audience for the next three months** — hiring managers, colleagues
   at work, or yourself as a user. Different answers reorder S3/S4 against S6.

---

## The rule this project earned

> Do not start a track because it is next. Start it because its condition is
> true, and stop it when the evidence says stop.

Phase 2 keeps it. S5 states what would make it not worth finishing. S1's
contract records *why* a relationship is unenforced rather than hiding it. S3
publishes the failure rate rather than the success rate. And the one item the
grill could not resolve — the licence — is written as a question with a stated
working assumption, not as an answer.
