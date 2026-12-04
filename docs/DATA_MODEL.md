# Data model — DFD and table schema

**Status: V1 (shipped).** This describes the model as built and running.
What changes in V2 is called out at the bottom, in one place, so nothing here
quietly describes a plan.

Snapshot taken **2026-12-03**. Row counts drift as the corpus grows; the shapes,
grains and keys do not. Regenerate the counts with:

```powershell
uv run .claude/skills/warehouse-audit/audit_warehouse.py
```

---

## 1. The one rule the whole model rests on

`spotify_track_id` (string) is the **only** join key in this system. It is the
primary key of the track dimension, the filename of every downloaded audio file
(`{spotify_track_id}.mp3`), the key the DSP features are written against, and
the foreign key in every fact. There is no second id system and no surrogate
key anywhere.

That is a deliberate constraint, not an accident of convenience: the moment a
second identifier exists, something has to reconcile them, and the reconciliation
is where a feature store silently starts describing the wrong song.

Deeper: [`concepts/bridge-key.md`](concepts/bridge-key.md).

---

## 2. Level-0 DFD — the system in context

Who talks to the system, and what crosses the boundary.

```mermaid
flowchart LR
    OWNER([Owner<br/>Spotify account])
    VISITOR([Visitor<br/>browser])
    SPOTIFY[/"Spotify Web API<br/>(external)"/]
    YT[/"YouTube<br/>(external, via yt-dlp)"/]
    AGENT([AI agent<br/>via MCP])

    SYS{{"Vercillo Analytics<br/>audio-agentic-pipeline"}}

    OWNER -- "PKCE consent, top tracks,<br/>playlist picks" --> SYS
    SPOTIFY -- "track + artist metadata<br/>(no audio features: removed Feb 2026)" --> SYS
    YT -- "audio stream (transient)" --> SYS
    SYS -- "search query" --> YT
    SYS -- "authorised reads" --> SPOTIFY
    VISITOR -- "page requests, chat questions" --> SYS
    SYS -- "corpus pages, charts,<br/>grounded answers" --> VISITOR
    SYS -- "schema, SQL results, insights" --> AGENT
    AGENT -- "tool calls" --> SYS
```

Two boundary facts that shape everything downstream:

- **Spotify no longer supplies audio characteristics.** `/audio-features` and
  `/audio-analysis` were removed in February 2026. Every acoustic number in this
  system is computed locally from audio. That removal is why the project exists.
- **A visitor is a reader.** In V1 only the owner's session writes to the corpus
  (D-99). A visitor's listening data is fetched, compared in memory, and
  discarded with their session.

---

## 3. Level-1 DFD — processes, stores and flows

```mermaid
flowchart TD
    subgraph EXT["External"]
        SP[/"Spotify Web API"/]
        YT[/"YouTube"/]
    end

    P1["1. Ingest metadata<br/><i>src/ingestion/fetchers.py</i>"]
    P2["2. Acquire audio<br/><i>src/ingestion/audio_downloader.py</i><br/>rate-limited, idempotent"]
    P3["3. Extract features<br/><i>src/dsp/feature_extractor.py</i><br/>83 numbers per track"]
    P4["4. Stage → Cleanse → Model<br/><i>src/warehouse/</i>"]
    P5["5. Build marts<br/><i>src/store/semantic.py</i>"]
    P6["6. Cluster + analyse<br/><i>src/analysis/</i>"]
    P7["7. Serve<br/><i>src/webapp/</i>"]
    P8["8. Ground + answer<br/><i>src/webapp/rag.py</i>"]

    D1[("D1 raw audio<br/>data/raw_audio/<br/><i>deleted after extraction</i>")]
    D2[("D2 feature cache<br/>data/feature_cache.db<br/><i>SQLite, source of truth</i>")]
    D3[("D3 staging<br/>Parquet, append-only")]
    D4[("D4 cleansed<br/>Parquet")]
    D5[("D5 modeled — star schema<br/>Parquet")]
    D6[("D6 marts<br/>Parquet, governed")]
    D7[("D7 spectrograms<br/>data/spectrograms/")]
    D8[("D8 chat log<br/>chat_log / chat_labels<br/><i>90-day retention</i>")]

    SP --> P1 --> D2
    P1 --> D3
    D2 -->|"track name + artist<br/>→ search query"| P2
    YT --> P2 --> D1
    D1 --> P3
    P3 --> D2
    P3 --> D7
    P3 -.->|"audio deleted"| D1
    D2 --> P4 --> D3 --> D4 --> D5
    D2 --> P5 --> D6
    D5 --> P6 --> D6
    D6 --> P7
    D2 --> P7
    D7 --> P7
    D6 -->|"grounding only —<br/>never raw rows"| P8
    P7 --> P8 --> D8
```

**Why the feature cache (D2), not the warehouse (D5), is the source of truth.**
The cache is what the ingestion worker writes to and what the app reads on the
request path; the warehouse layers are rebuilt *from* it. Treating the warehouse
as authoritative meant a rebuild could resurrect rows the cache had already
quarantined — so the direction of truth is fixed, and the marts are materialized
from the cache (journal #35).

**Where the LLM can and cannot reach.** Process 8 reads the governed marts (D6)
and the session's own grounding. It has no path to D2, no path to the Spotify
client, and no write path anywhere. That is the shape that makes the
prompt-injection gate meaningful: a hostile track name reaches the model inside a
tool *result*, and the worst it can do is produce a bad sentence.

---

## 4. Layers and what each one is for

| Layer | Path | Materialization | What it is |
|---|---|---|---|
| **Source** | Spotify API, YouTube | — | External, uncontrolled |
| **Operational** | `data/feature_cache.db` | SQLite, mutable | The worker's working set and the app's read path. **Source of truth.** |
| **Bronze — staging** | `data/warehouse/staging/` | Parquet, append-only, timestamped | Raw fetch, unmodified. Keeps the evidence of what the API actually said. |
| **Silver — cleansed** | `data/warehouse/cleansed/` | Parquet, rebuilt | Typed, deduped, validated. One row per entity. |
| **Gold — modeled** | `data/warehouse/modeled/` | Parquet, rebuilt | Star schema. Denormalized on purpose (ADR-002) so an agent can answer without joins. |
| **Marts — semantic** | `data/marts/` | Parquet, rebuilt from the cache | The governed surface the app and the LLM consume. Carries its own dictionary and caveats. |

Every layer below Source is a **full idempotent rebuild**: re-running the
pipeline on an unchanged corpus produces the same tables. Nothing is incremental,
because at this size correctness is worth more than the minutes.

Deeper: [`concepts/layers-and-grain.md`](concepts/layers-and-grain.md).

---

## 5. Table schema

### 5.1 Gold — star schema (`data/warehouse/modeled/`)

| Table | Grain (one row per…) | Primary key | Rows | Columns |
|---|---|---|---|---|
| `dim_tracks` | track | `spotify_track_id` | 1,918 | 11 |
| `dim_artists` | artist | `artist_id` | 907 | 6 |
| `dim_time_range` | listening window | `time_range_key` | 3 | 5 |
| `fact_track_features` | **track** | `spotify_track_id` | 1,918 | 89 |
| `fact_listening_features` | **track × time window** | (`spotify_track_id`, `time_range`) | 151 | 93 |
| `cluster_assignments` | track × model | (`spotify_track_id`, `model_id`) | 117 | 8 |
| `column_descriptions` | feature column | `column` | 93 | 2 |

**Two fact grains, and they are not interchangeable.** `fact_track_features` is
one row per track — the acoustic truth about a recording, independent of who
played it. `fact_listening_features` is one row per track *per listening window* —
the same acoustics joined to a rank in a window. Mixing them is how a corpus
average gets silently weighted by play history: a song in all three windows
would count three times.

```mermaid
erDiagram
    dim_tracks ||--o| fact_track_features : "spotify_track_id"
    dim_tracks ||--o{ fact_listening_features : "spotify_track_id"
    dim_time_range ||--o{ fact_listening_features : "time_range"
    dim_artists ||--o{ dim_tracks : "primary_artist_id"
    dim_tracks ||--o{ fact_section : "spotify_track_id"
    dim_tracks ||--o{ cluster_assignments : "spotify_track_id"
```

**Columns — `dim_tracks`** (grain: track; PK `spotify_track_id`)

| Column | Type | Note |
|---|---|---|
| `spotify_track_id` | string | **PK / bridge key** |
| `track_name` | string | untrusted external text — escaped on display |
| `artist_names` | string | all credited artists, joined |
| `primary_artist_name` | string | |
| `primary_artist_id` | string | FK → `dim_artists.artist_id` |
| `duration_ms` | int | Spotify's duration, not the acquired file's |
| `album_name`, `album_id`, `album_type` | string | |
| `album_release_date` | string | the input to the decade/era analysis |
| `isrc` | string | the recording identity used for duplicate detection |

The exporter's column floor for `dim_tracks`, `fact_track_features` and the other
gold tables is pinned in [`gold_schema_manifest.json`](gold_schema_manifest.json)
and enforced by a test: columns may be **added** freely, but a documented column
that stops being written fails the build. That test exists because an exporter
change once narrowed `dim_tracks` from 11 columns to 6 and nothing failed —
nothing consumed the dropped columns, so the only thing that broke was the
promise this document makes.

**Columns — `fact_track_features`** (grain: track; PK `spotify_track_id`; 89 columns)

Grouped rather than listed, because the group is the unit that means something:

| Group | Columns | What it is |
|---|---|---|
| Key | `spotify_track_id`, `artist_names`, `duration_ms`, `duration_sec` | identity + context |
| Rhythm | `tempo_bpm`, `beat_count`, `beats_per_sec`, `onset_*` | how it moves |
| Loudness / dynamics | `rms_mean`, `rms_std`, `loudness_*` | how loud, how varied |
| Timbre | `mfcc_mean_0…12`, `mfcc_std_0…12` | the "colour" of the sound |
| Spectral shape | `spectral_centroid_*`, `spectral_bandwidth_*`, `spectral_rolloff_*`, `zcr_*` | brightness, width, noisiness |
| Harmony | `chroma_mean_A…G#`, `chroma_std_A…G#`, `estimated_key`, `estimated_mode`, `harmonic_ratio` | pitch content |
| Provenance | `dsp_version`, `match_confidence`, `extracted_at` | which extractor ran, and how sure the audio match was |

The frozen **77-dimension vector** used for similarity and clustering is the
subset named by `VECTOR_77_COLUMNS` in `src/analysis/clustering.py` — a contract,
not a `SELECT *`. The table carries more columns than the vector uses; adding a
column must never silently change what "similar" means.

Deeper: [`concepts/features.md`](concepts/features.md).

### 5.2 Within-track facts (`data/marts/`)

| Table | Grain | Key | Rows | Note |
|---|---|---|---|---|
| `fact_section` | **track × section** | (`spotify_track_id`, `section_index`) | 8,629 | the song's own structure — where it changes |
| `section_summary` | track | `spotify_track_id` | 1,918 | the section fact rolled up to one row |
| `track_perceptual` | track | `spotify_track_id` | 1,918 | the plain-language layer over the raw numbers |

`fact_section` is the second real fact grain in the system: 8,629 sections across
1,918 tracks, roughly 4.5 sections per song. It is what makes "your typical
track's loudness arc" a measured statement rather than a vibe.

### 5.3 Semantic marts — what the app and the LLM read (`data/marts/`)

| Table | Grain | Key | Rows | Cols | Consumed by |
|---|---|---|---|---|---|
| `track_card` | track | `spotify_track_id` | 1,918 | 27 | `/song`, `/library`, chat entity cards |
| `artist_rollup` | artist | `primary_artist_id` | 922 | 8 | `/artists`, `/artist/{id}` |
| `feature_dictionary` | feature | `column` | 15 | 9 | chat grounding, `/explore` labels |
| `feature_stats` | feature | `column` | 14 | 18 | z-scores and percentile ranks |
| `raw_feature_dictionary` / `raw_feature_stats` | feature | `column` | 83 | 7 / 19 | the full unfiltered feature plane |
| `corpus_facts` | **corpus** (one row) | — | 1 | 14 | headline numbers, `/eras`, docs |
| `cluster_profile` | cluster | `cluster_id` | 2 | 13 | `/analytics` bucket descriptions |
| `era_profile` | decade | `decade` | 6 | 7 | `/eras` |
| `duplicate_flags` | track | `spotify_track_id` | 203 | 2 | the dedup overlay everywhere |
| `feature_catalog` | feature | `column` | 14 | 5 | `/explore` axis options |

Three properties of this layer are the point of having it:

- **`feature_dictionary` carries its own caveat as a row**, not as a comment in
  code. A feature whose derivation has a known limitation says so in the data,
  so any consumer — the app, the LLM, an agent over MCP — sees the caveat at the
  same time as the number.
- **`track_card` has a `feature_valid` gate.** A track whose extraction is
  suspect is excluded from superlatives, so "your loudest song" cannot be a
  broken extraction.
- **`population_n` rides on the card.** Every percentile on the page can be read
  against the population it was computed over.

### 5.4 Operational store (`data/feature_cache.db`, SQLite)

The source of truth. 15 tables; the ones that carry the model:

| Table | Grain | Key | Note |
|---|---|---|---|
| `track_features` | track | `spotify_track_id` | the extracted features, as JSON + projected columns |
| `track_meta` | track | `spotify_track_id` | name, artist, art, popularity, release date |
| `extraction_jobs` | track | `spotify_track_id` | the queue: state, attempts, error |
| `track_provenance` | **acquisition event** | `id` (append-only) | where the audio came from and how confident the match was. Soft ref to the bridge key, deliberately **not** unique — a re-extraction appends. |
| `track_perceptual` | track | `spotify_track_id` | derived plain-language layer |
| `artist_meta` / `artist_profiles` | artist | `artist_id` | genres, followers, image |
| `playlist_tracks` | **playlist × track** | (`playlist_id`, `spotify_track_id`) | membership; nothing joins on `playlist_id` as a hard FK |
| `playlist_imports` | playlist | `playlist_id` | whether a walk **reached the end** — which is what lets a finished playlist count what it found |
| `cluster_models` / `track_clusters` | model / track × model | | clustering runs and assignments |
| `chat_log` | **LLM turn** | `id` | question, grounding sent, raw + parsed reply, source, cost. Keyed on a random `chat_session_id`, never the auth session. 90-day retention, disclosed on `/privacy`. |
| `chat_labels` | graded turn | `id` | the human grades that become the next eval set |
| `worker_heartbeats` | worker | `worker_id` | liveness |
| `schema_migrations` | migration | `name` | applied additive migrations |

**`track_provenance` is append-only on purpose.** Every other table answers
"what is true now"; this one answers "how did we come to believe it". The
current row is the latest per bridge key. That is what lets a visitor check that
the analysed audio is actually the song it claims to be — and what lets a bad
matcher version be identified after the fact rather than argued about.

---

## 6. Data quality — where it is enforced

Quality is asserted in the pipeline, not inspected afterwards:

| Check | Where | What fails |
|---|---|---|
| 26 warehouse invariants | `.claude/skills/warehouse-audit/audit_warehouse.py` | any flag TRUE |
| Gold column floor | `gold_schema_manifest.json` + test | a documented column stops being written |
| Bridge-key integrity | warehouse tests | an orphan fact, a duplicate PK |
| `searchable_ids` | `src/store/cache.py` | never enqueue a track with no stored name |
| Duplicate / twin detection | `duplicate_flags` | the same recording voting twice in an aggregate |
| `feature_valid` | `track_card` | a suspect extraction reaching a superlative |
| Docs freshness | `scripts/docs_facts.py` + test | a number in the public docs drifting from the system |

Deeper: [`concepts/trust-and-data-quality.md`](concepts/trust-and-data-quality.md).

---

## 7. What V2 changes

One thing, and it changes the grain of the model rather than adding to it.

V1 has **one shared corpus** with no per-user attribution. Every write is
therefore gated to the owner (D-99), which is what makes the privacy page true,
and the comparison base on every page is the owner's library.

V2 introduces a **membership fact at (user × track)** (D-92) so a viewer's
library is their own and the comparison base is named honestly. That is a new
grain, not a new column: `corpus_source` as a single stamp on the track was
rejected because it records only the *first* writer, which loses the owner a song
the moment a colleague's session reaches it first.

Nothing in sections 1–6 is waiting on V2. The V2 plan is in
[`PHASE2_ROADMAP.md`](PHASE2_ROADMAP.md).
