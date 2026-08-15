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
| Worker drain rate | **4.08 tracks/min** | one import chunk per 30 s poll enqueues 100/min — a **24.5× runaway** without a water mark |
| `data/` footprint | 502.9 KB/track | ~492 GB · **5.76 TB** YouTube egress |
| `all_features()` | 1.32 s, 10,956 B/track | **11 GB RAM · 11.2 min per call** |
| Mart rebuild | 1.96 ms/track | 32.7 min |
| Similarity (`math.dist` scan) | 7.7 ms | **~4 s per query** |
| LLM playlist classify (gemma4:e4b, 66-track) | 354/hr | **118 days of GPU** |

> **The serving ceiling is ~15k tracks** — 7.8× headroom, not 523×. Any corpus
> target above it contains an uncosted re-platform.

**Corpus target: 8,000 analysed, with a mandatory stop-and-measure at 4,000**
(D-88). 15k is not a target but a wall — mart rebuild reaches 29.4 s there,
which *is* the poll interval, so the worker stops draining while it rebuilds.
⚠️ **The 15k figure is disputed and gates the spend:** `all_features()` measured
0.21 s warm / 2,376 B per track on 2026-08-14 against 1.32 s / 10,956 B on
2026-08-13. **Re-measure the rebuild chain end-to-end at 4,000 tracks before
committing ~25 days of worker time.**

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

### S5 — Acquisition, in five parts *(~5 sessions, after S0)*

**Rewritten 2026-08-14** (D-86…D-90). The original one-session slice assumed
public playlists were unreadable and that 309 unanalysed playlist tracks were
free label supply. Both were wrong; the corrected shape is below.

**No size cap, ever.** `PLAYLIST_IMPORT_CAP = 50` is a per-click CHUNK size —
skip-then-cap paging with a resume offset derived from `len(known)`. Any
playlist, any size, in chunks. (`MAX_CURATED_PLAYLIST = 200` is a separate
*eval* filter; do not conflate them again.)

| Slice | What it builds | Sessions |
|---|---|---|
| **S5a** | **See all 97 playlists.** Page `fetch_user_playlists` (today `limit=50`, no loop → **40 importable playlists / 1,580 memberships invisible**, and a direct POST for one falsely says "that isn't your playlist"). Persist `snapshot_id` + `track_total` on `playlist_imports`, and `position` on `playlist_tracks` (already computed at `fetchers.py:572`, discarded today) | 0.5 |
| **S5b** | **Factor `advance_one` out of the route** — `app.py:1540-1681` → `src/store/playlist_import.py`, so route and driver share one walk. Two copies of skip-then-cap resume logic drift, and the drift is an offset that silently skips tracks (the 411-stranded incident) | 1 |
| **S5c** | **The continuation driver**, inside the existing worker poll, **default OFF**, **owner-scoped only** (visitor tokens never refresh — `sessions.py` is in-memory with a 1 h TTL, by design; only the file-cached PKCE token auto-refreshes). Queue-depth water mark, global cooldown, **`Retry-After` honoured for the first time in this codebase**, stall-at-5-errors, new `IMPORT_STALLED` flag | 1 |
| **S5d** | **Fairness** — three columns and one `ORDER BY`. **Ship while the queue is empty** | 0.5 |
| **S5e** | **Owner-only URL import** — parser for `open.spotify.com/playlist/{id}` / `spotify:playlist:{id}` / bare id, regex tightened to exactly 22 base62 chars, `_is_owner` gate, one `GET /playlists/{id}` per chunk for `items.total` + `snapshot_id`, every row stamped `corpus_source='public_playlist:{id}'` | 1 |
| **S5f** | **Stratum-deficit prioritisation + the stop rule** — score a candidate playlist from one page of items against the corpus's era × popularity deficit (**pre-2000 is 8.8% of the corpus today**). Rolling-window failure-rate flag to separate "YouTube started blocking us" from "these tracks are obscure" | 0.5 |

**The stop rule, which is the point:** re-run the harness after the first **2,000
new tracks** and report the delta on the 93-seed obscure stratum. **Acceptance is
the delta, not the row count.** If it does not move, stop importing.

**Two hazards recorded so they are not rediscovered:**

- **Unattended deletion.** `remember_playlist_tracks(replace=exhausted)` drops
  membership rows when a walk completes. Under a driver, a curator who rebuilds a
  471-track playlist as a 12-track one silently destroys 459 membership rows,
  changing every "N of M analyzed" and the co-membership signal. Nothing watches
  for it. **The driver never passes `replace=True`**; it records the diff and
  flags any pass dropping >10% for owner review.
- **A public paste box would be an open ingest surface.** Any visitor could push
  a 10,000-track playlist into the shared corpus and buy 41 hours of the single
  worker. Owner-only, fail-closed, stated in the docstring.

**Prerequisite, not optional: S0 lands first.** Without `corpus_source`, bulk
import mixes a stranger's curation into the taste story, `/eras` and the cluster
labels **with no unmixing path that respects the bridge key** — only row
deletion. And `/queue` is a public 30-second-refresh page rendering track names;
a driver turns that leak into a firehose.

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

## The 2026-08-15 re-scope — what the app is FOR

**Ratified D-91…D-98** after three consults, every figure live-probed. The owner
resolved a tension this document had been carrying: the app was trying to be a
personal tool *and* a corpus-scale statistics demo on 1,900 tracks, and those
pull against each other.

> **The rows you SEE are yours. The population you are COMPARED against is the
> whole analysed set, named on screen.**

Neither half works alone. Per-viewer scoping by itself kills every comparative
surface (a pilot library is ~39–150 tracks; at that n a percentile is noise, the
signature is a z of a mean against its own mean, `/eras` misses its
20-per-decade floor). A shared population by itself is the status quo the owner
objected to. Together they fix the real defect — corpus claims rendered in a
personal voice with the population unnamed.

### The three new facts that reshape the build

| Finding | Consequence |
|---|---|
| **`corpus_source` cannot express ownership** — it is a first-writer stamp, so the owner loses a song the day a colleague logs in first (D-92) | S0 grows a **membership fact at (user × track)**. One physical store, never per-user copies |
| **"Add our Spotify key to the large dataset" is backwards** (D-93) | Build a reference table keyed by MBID and a **bridge** attaching ~60% of *our* tracks. The enriched dataset grows *our* rows |
| **The planes are not in one feature space, and no download fixes it** (D-94) | The reference plane supplies **LABELS, never FEATURES**. Train our model on our 77 dims to predict AcousticBrainz's 18 label families |

### The re-sequenced plan

**S0′ → S1′ → R0 → R1 → R4 → R2 → S3 → S6′ → S2′ → S4 → R3 → S7** — ≈17.5
sessions against the ratified ≈16. The reference plane is **roughly free, paid
for out of S5**.

| Slice | Fate | Sessions |
|---|---|---|
| **S0′** leak fix **+ ownership** | Survives, bigger. Membership fact + `corpus_source` for provenance. Still **BLOCKING** | 1 → **1.5** |
| **S1′** the contract | Bigger, and that is the win — add `plane: personal/shared/reference` per table; `CONTRACT_DRIFT` then enforces the *architecture*, not just columns | 1.5 → **2** |
| **R0** the bridge | `ab_bridge.parquet` + MB client + four audit flags + the D-72 benign-duplicate branch. ~40 requests for the whole corpus | **1** |
| **R1** the label plane | AB high-level for ~1,170 covered tracks: **~15 min of API calls**, then the 37 GB dump the same week as the durable asset | **1** |
| **R4** the reliability gate | The four-clause bar written down, the **stability metric implemented**, both models re-judged, UI wording changed | **1** |
| **R2** one supervised model, done right | Our 77 dims → one AB label family. Balanced accuracy + AUC held out, majority-class baseline printed beside it. The template every later ML section copies. **If it fails the bar, publish that** | **1.5** |
| **S3** reliability + SLOs | Unchanged, promoted — "every ML section has a performance indicator" *is* this slice | **2** |
| **S6′** copy scrub | Bigger and load-bearing: D-91 *is* a copy change | 1.5 → **2** |
| **S2′** Power BI | Smaller — personal-only removes "whose data is this" from every measure | 1.5 → **1** |
| **S4** `/platform` | Unchanged | **1.5** |
| **R3** concordance harness | Tempo + key over the overlap; prototyped at n=77 (AGREE 75.3%, key EXACT 40.3%) | **1** |
| **S5** acquisition | **Mostly CUT.** Keep **S5a** (1,580 invisible memberships — more truth-set than any import) and **S5b** (a defect fix). Park S5c–S5f | 5 → **1.5** |
| **S7** harness repo | Unchanged, independent | 1–2 |

### The model verdicts, re-measured 2026-08-15

| Model | Number | Verdict (D-95) |
|---|---|---|
| Similarity, corpus-wide | recall@10 **0.0557** [0.0494, 0.0623] vs popularity **0.0821** | **Fails** — `beats_popularity: false` |
| Similarity, obscure stratum | 0.038 vs 0.005, **7×**, non-overlapping CIs | **Passes** — re-label to name the stratum |
| Clustering | silhouette **0.1765**, 0/20 shuffles reached it | Real. Say *"two broad tendencies"*; **p ≤ 0.048 is the floor for 20 shuffles**, and **drop z = 461.8** |
| Cluster label stability | **never measured** | The decisive gap — R4 |
| Drift bands | **noise at small n** (D-96) — 0.461 median at n=20 with zero true drift | Replace fixed brackets with a per-user permutation null |

**Nothing is deleted** (owner, D-95). The eval artifacts — including the two
reversals — are the strongest portfolio asset here; deleting a model deletes the
evidence that it was measured.

---

## What is NOT in Phase 2, and why

| Not doing | Reason |
|---|---|
| MPD intake | Licence verified **three times**; owner's approval document not yet read (D-78). Off the critical path until the clause can be quoted. Also US-only, EU-excluded, frozen Nov-2017 — a coverage argument no licence can cure. **But its residual value is already captured without it** (D-90): the published evaluation protocol is reproducible on our own corpus, and the literature's four findings are in hand |
| The 1M-track gate | D-77 — 170 days of CPU / 118 days of GPU, and it does not unblock what it gates (constraint is label supply) |
| Private `audio_data_mart` repo | D-82 — uncommittable at ~8,800 tracks, breaks two guard tests **open**, and the repo is already public |
| LLM playlist classification | D-84 — loses to a free baseline exactly where it matters, and inverts the derive-canonical-names invariant |
| An availability SLO | D-83 — incoherent on a deliberately on-demand host |
| Power BI service publishing | Needs Pro, and egresses personal listening data to a cloud tenant. Desktop-local keeps the whole value |
| Global artist/song name scrub | D-79 — inventoried route by route; leaves a statistics demo and deletes the provenance artifact |
| Deleting the engineering record | D-80 — the roadmap's own most-transferable asset; promote it (E2) instead |
| Phase 5 AcousticBrainz **as a feature source** | D-94 — only 3 of 77 dims are comparable, and no published Essentia↔librosa calibration exists. **AcousticBrainz returns as a LABEL source, which needs no comparability at all** |
| The 589 GB AcousticBrainz low-level JSON dump | D-94 — does not fit (768 GB free, before decompression). The 37 GB high-level dump is the one |
| Million Song Dataset | Its features are **Echo Nest = Spotify**; ingesting it would smuggle Spotify-derived acoustic features back in through a side door and break the project's central honesty claim. Same warning on FMA's bundled `echonest.csv` |
| MusicBrainz genre tags | **CC BY-NC-SA 3.0, not CC0** — tags are supplementary data, so using them changes the licence class of the warehouse and infects derivatives with ShareAlike |
| Threaded acquisition · re-adding FAISS | D-74 / `DELETIONS.md`, unchanged |

---

## Still open — the owner's to answer

1. **The approval document.** Which of the four programs, and can the grant
   clause be quoted? Until then: download-access-only. *(D-78)*
2. **Pilot-user audio.** Does a pilot user's audio still enter the shared
   feature store while only metadata is scoped? *(S0's owner gate)*
3. **Primary audience for the next three months** — hiring managers, colleagues
   at work, or yourself as a user. Different answers reorder S3/S4 against S6.
4. **IDF weighting vs the 200-track eval cut** (D-90). The literature's answer to
   "a 1,004-track library dump is weaker evidence than a 29-track curated set" is
   to **downweight tracks by playlist frequency**, not to exclude playlists by
   size. Better instrument — but it changes the recorded recall@10 of 0.0534 and
   breaks comparability with everything measured so far. Owner's call; ingestion
   is unaffected either way.
5. **Re-probe the public-playlist path before S5e** (D-86). One account, one day,
   dev mode, and it contradicts Spotify's own documentation. If they enforce what
   they document, URL import dies as a mid-walk 404.
6. **Download the 37 GB AcousticBrainz high-level dump** — owner's hand, same
   week as R1. The API has answered for 3.5 years past its announced shutdown;
   R1 bootstraps from it, but a half-populated label plane that can never be
   completed is the failure mode. *(D-94)*
7. **Any `tempo_bpm` change off the back of R3 is a D-67 Tier-A re-extraction** —
   ~1,965 × 14.7 s ≈ 8 hours, plus a cluster retrain, perceptual re-blend and
   gold re-export. Owner signature required before R3's result is acted on.

---

## The rule this project earned

> Do not start a track because it is next. Start it because its condition is
> true, and stop it when the evidence says stop.

Phase 2 keeps it. S5 states what would make it not worth finishing. S1's
contract records *why* a relationship is unenforced rather than hiding it. S3
publishes the failure rate rather than the success rate. And the one item the
grill could not resolve — the licence — is written as a question with a stated
working assumption, not as an answer.
