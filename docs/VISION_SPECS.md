# Vision Specs & Value Audit — the two candidate directions (2026-07-08)

**Context.** All epics A–E of [`APP_SPEC.md`](APP_SPEC.md) are built and live at
`vercilloanalytics.com`. Two candidate visions for what's next; this doc specs
both and audits **aggro** (effort/risk/annoyance) vs **value** (user experience
+ portfolio signal). Decision framework: the portfolio lens (pipelines, data
quality, DX, AI-on-data-infrastructure) + the $0 local-first constraint (D-16).

---

## Vision A — KB-driven LLM engineering upgrades

**Source.** `llm_knowledge_base/` (synced 2026.07.07): 7 proven technique
cards from the *Foundations of Language Models* course. Reviewed card-by-card
against the live app; the honest finding is that Vision A is **not one product
— it's three surgical upgrades and two deliberate rejections.**

### A1 — Gold eval set for `/ask` + `/classify` ⭐ (the keeper)

Per the `gold-eval-sets` card: the LLM surfaces currently have **zero
measurement instrument** — we can't tell if a prompt/grounding change helps.

- **Build:** `evals/golden_taste.jsonl` (n≈15–20, versioned): fixed synthetic
  taste contexts → expected-answer *facts* (not prose): must-cite entities,
  must-not-invent list, archetype name. A **deterministic grader** (regex/set
  membership — no LLM judge needed at this size) scores the deterministic
  fallback AND the LLM path; report disaggregated per question type next to a
  trivial baseline. CI job runs the fallback path on every push ($0, no key).
- **Teacher-propose → human-verify** (per the distillation card) to grow the
  set later; leakage-guard by id and name.
- **Why it matters:** "LLM evals" is the strongest hiring signal in the
  agent-engineering conversation right now, and the card's method is exactly
  the credible version: versioned set, majority-class baseline, per-dimension
  disaggregation.

### A2 — Structured output contracts for the LLM calls (small, do with A1)

Per `structured-output-json`: `TasteRAG._llm_answer/classify` currently parse
prose. Move both to a JSON schema (`thoughts` field ordered FIRST, then
`answer`, `cited_entities`) — giving the grader (A1) machine-checkable
citations and killing a whole class of parse flakiness. Include the card's
gotchas: fence-stripping, never-swallow-parse-errors-silently.

### A3 — Ollama local-LLM path (✅ DONE 2026-07-11)

**Status: SHIPPED. `WEBAPP_LLM_MODEL=ollama:gemma4:12b` routes /ask + /classify
to the local model ($0, no key); the deterministic fallback is the automatic
safety net; the model warms on webapp startup (avoids the ~90s cold load).**
The F0 golden evals ran exactly as intended: gemma4 first scored **5/15** (vs
the deterministic template's 15/15), failing `must_cite` by paraphrasing labels
and not naming artists — so the grounding contract was tightened (name real
artists/tracks; reuse labelled results VERBATIM), recovering to **9/15**
(must_cite 4→8, classify 1→3; no_invention 15/15, archetype 5/5 throughout —
zero hallucination). **Owner decision (measured, not vibes): ship gemma4 as
the live default** — the misses are paraphrases not fabrications, and the warm
prose beats the template. Journal #25. Original validated plan below.

- **Hardware:** RTX 4070 Ti, 12,282 MiB VRAM (≈3.9 GB resident desktop use).
  Ollama 0.31.1 installed and serving.
- **Installed models (validated via `ollama list`):** gemma4:12b (7.6 GB),
  gemma4:e4b/latest (9.6 GB), gemma3:12b, qwen3:8b (5.2 GB), qwen2.5vl:7b
  (vision), gemma2:2b, nomic-embed-text, recipe-classifier v3/v4 (course
  artifacts).
- **Model choice (owner: "use gemma4"):** **`gemma4:12b`** — best quality that
  fits VRAM. `gemma4:e4b` (9.6 GB) would spill to CPU on this card; retire
  `gemma2:2b` from this role. **`qwen3:8b`** is the fast fallback.
- **Live smoke finding:** default load ran **29% CPU / 71% GPU** — Ollama's
  262,144-token default context inflates the KV cache past free VRAM. Fix:
  request `options={"num_ctx": 8192}` (grounding is ~2K tokens) → weights + KV
  fit fully on-GPU. Also: gemma4:12b is a **thinking model** — pair
  `format="json"` (Ollama enforces valid JSON) with the A2 schema's
  `thoughts`-field-first pattern so reasoning lands inside the contract.
- **Implementation sketch (one slice, later):** `rag.py` routes on
  `WEBAPP_LLM_MODEL=ollama:gemma4:12b` → `ollama.chat(model=…,
  format="json", options={"num_ctx": 8192, "temperature": 0}, keep_alive=…)`;
  same A2 schema + parser; deterministic fallback unchanged. Teacher role
  (golden-answer proposals for A1) = same gemma4:12b + **human verify** — the
  distillation card's same-family-bias caveat applies, the verify pass is the
  guard.

### Deliberate rejections (the KB's own lessons argue against)

- **Vector-store RAG for `/ask`** — the `rag-and-retrieval` card: *"small
  corpora of structured rows don't need vectors"* and *"bad retrieval is
  negative information."* Our grounding is a per-user structured context that
  fits in one prompt; chromadb here is résumé theater. **No.**
- **Fine-tuning an adapter** — prompting hasn't plateaued (barely explored);
  the `finetuning-data-design` card's own precondition fails. **Not now.**
- **Teacher-labeling track moods from metadata** — journal #9 already proved
  the metadata is too sparse to teach anything. **No.**

**Aggro/value:** A1+A2 = **low aggro, high value** (2–3 slices, all synthetic,
CI-friendly). A3 = medium aggro, medium-high value, cleanly separable.

---

## Vision B — The Audio-Feature Explorer + derived perceptual features ⭐⭐

**The vision (Jordan):** analytic datasets → an interactive dashboard where a
user picks an audio feature (danceability, loudness, time signature…) and
explores charts + visual clustering around it.

**The narrative unlock.** Spotify's `get-audio-features` is **officially
Deprecated** (verified today — banner on the reference page). The 13 fields it
served are beloved and gone. **We rebuild them from raw audio** on our own DSP
— with honest confidence tiers — and let users explore ALL our features, not
just 13. That's the whole project's thesis ("the deprecation promoted us from
consumer to producer," journal #1) made user-visible.

### B1 — The derived perceptual feature layer (`perceptual-v1`)

A **pure transform over the cached 82 columns** — no re-extraction, applies
instantly to every cached track, versioned like a model:

| Spotify field | Tier | Derivation from our features |
|---|---|---|
| tempo | ✅ measured | `tempo_bpm` (have) |
| key / mode | ✅ measured | `estimated_key` / `estimated_mode` (have) |
| duration | ✅ measured | `duration_sec` / metadata `duration_ms` (have) |
| loudness (dB) | ✅ measured | `20·log10(rms_mean)` → dBFS (direct) |
| energy | 🔨 derived | z-blend: `rms_mean` + `onset_strength_mean` + rolloff |
| danceability | 🔨 derived | tempo-band score (~90–150 sweet spot) × pulse clarity (`onset_strength_mean/std`) × beat density |
| acousticness | 🔨 derived | high `harmonic_ratio` + low `spectral_centroid/flatness/zcr` |
| speechiness | 🔨 derived | high `zcr` + high flatness + low harmonicity |
| brightness, punch, dynamics… | 🔨 derived | our own perceptuals beyond Spotify's 13 (already banded in `taste.py`) |
| valence (“mood”) | ⚗️ experimental | mode + tempo + brightness heuristic — labeled a *proxy*, shown with a confidence caveat |
| instrumentalness | ⏭ v2 *(moved from experimental during F1)* | summary statistics can't see vocals — an honest proxy needs frame-level analysis/source separation; shipping a fake one would cost the tier system its credibility |
| time_signature | ⏭ v2 | needs a new DSP pass over audio (librosa beat/meter) → extractor addition + corpus re-run; defer |
| liveness | ❌ out | crowd-noise detection isn't honestly derivable from our features |

Each derived feature: 0–1 normalized against the cached population
(percentile-calibrated), formula recorded in the catalog. **Tiers are shown in
the UI** — honesty as a feature, exactly the project's brand.

### B2 — The analytic datasets (gold marts, Parquet + cache tables)

| Dataset | Grain | Powers |
|---|---|---|
| `feature_catalog` | one row per feature | the picker: friendly name, unit, tier (measured/derived/experimental), description, formula/provenance — extends the existing `column_descriptions` |
| `feature_stats` | feature × histogram bin + percentiles | population distribution charts without shipping raw rows |
| `track_perceptual` | bridge key | per-track derived features (cache table + Parquet mart) |
| per-user overlay | computed at request | "your tracks" markers + percentile chips |

Built by a versioned script (`scripts/build_feature_marts.py`), re-run as the
cache grows; audited by extending `warehouse-audit` (catalog/actual-column
parity — the D-4 exact-contract discipline applied to the new layer).

### B3 — The Explorer dashboard (`/explore`)

Server-rendered, D-14-compliant (form GET + SVG; HTMX only if needed):

- **Feature picker** (from the catalog, grouped by tier, with descriptions).
- **Distribution view:** population histogram + the user's tracks overlaid as
  dots + their percentile chip ("your Hexagons is louder than 91% of the
  corpus").
- **Feature × feature scatter:** pick X and Y → all cached tracks, colored by
  the existing sound clusters, user's tracks ringed (reuses the validated
  palette + map machinery from Epic C).
- **Per-window strip:** the feature's mean per time window → "your recent
  listening is 12 bpm faster."
- Deep-dive pages gain a "explore this feature" link per stat.

**Charts follow the dataviz-skill procedure again** (validated palette,
secondary encoding, tooltips).

### B4 — stretch (later): audio-analysis-style time series

Spotify's second deprecated endpoint (`get-audio-analysis`) served *within-
track* structure (beats, sections, loudness curve). Our extractor already
touches the frames — persisting a small per-track time series (RMS curve +
beat times) at extraction time would power a loudness-over-time chart on the
deep-dive page next to the spectrogram. Requires re-extraction to backfill →
schedule with B-v2 alongside time_signature.

**Acceptance (B1–B3):** a user picks any catalog feature and sees the
population distribution with their own tracks overlaid and percentile-ranked;
derived features carry visible tiers; `feature_catalog` row count == served
features (audited); marts rebuild idempotently from the cache; charts pass the
palette validator. All synthetic-tested; zero new external cost.

---

## The audit — aggro vs value

| | **A1+A2 evals + contracts** | **A3 Ollama** | **B explorer (B1–B3)** |
|---|---|---|---|
| Aggro (effort) | **Low** — 2–3 slices, no new infra | Medium — service mgmt, latency tuning | **Medium-high** — 3–4 slices (derivations, marts, dashboard) |
| Aggro (risk) | Minimal (synthetic, CI) | Model quality unknowns | Main risk = *over-claiming* derived features → mitigated by tiers + percentile calibration |
| User value | Invisible (quality guard) | $0 real LLM answers | **High — the most fun, shareable surface in the app** |
| Portfolio value | **High** (LLM evals = hiring signal) | Medium-high (local LLM ops) | **Very high** — analytics engineering + feature engineering + the "rebuilt the deprecated API" story |
| Dependency | Guards what B's grounding will touch | Independent | Builds directly on Epic A cache + Epic C clusters |
| $0 constraint | ✅ | ✅ (its whole point) | ✅ |

## Recommendation (Jordan decides)

**Epic F = Vision B (B1→B2→B3), with A1+A2 folded in as its first guard-rail
slice.** Rationale: B is the user-facing flagship and the strongest portfolio
arc; its new grounding data (percentiles, perceptual features) will flow into
`/ask`/`/classify`, which is precisely when you want A1's eval set watching.
A3 (Ollama) queues behind as its own optional epic. Rejected items stay
rejected — the KB's best contribution is knowing when *not* to reach for a
tool.

**Proposed build order:** F0 = A1+A2 (eval harness + JSON contracts) → F1
derived features + catalog → F2 stats marts + audit extension → F3 `/explore`
dashboard → F-v2 (time_signature + loudness-curve time series, needs
re-extraction).

---

# Roadmap — remaining build sequence (2026-07-09)

**Where we are:** the audio-feature engine is ~complete. Of Spotify's **13
track-level audio-features** we've rebuilt **10 reliably** — tempo, key, mode,
loudness, duration, time_signature (measured); energy, danceability,
acousticness, speechiness (derived) — plus **3 Spotify never offered**
(brightness, punch, dynamics), plus valence as a *labelled* experimental proxy,
plus the within-track **loudness curve** (F-v2a). **Deliberately NOT faked:**
`valence` and `liveness` are learned perceptual judgments with no honest DSP
version (keep valence as a labelled proxy; skip liveness). **`instrumentalness`
is REMOVED from the roadmap** — an honest version needs source separation, and
the tier-credibility cost isn't worth it (the F1 call, reinforced by journal
#19).

## Finding — `popularity` is Deprecated, NOT removed (verified 2026-07-09)

A live check of `GET /tracks` (journal #14 ethos: verify, don't trust the doc)
shows `popularity` is still returned, labelled **Deprecated**. Our own
`.agent_prompts/01` guardrail + CLAUDE.md rule 3 + `fetchers.strip_deprecated_
fields` are **over-cautious** — they call it "removed" and strip it. Reality:
available now, may vanish later. **Decision (recommend):** capture it as
**optional context metadata** — NOT an acoustic feature (it's *fetched*, not
derived — stay honest), and **NOT an ML input** (Spotify's terms forbid
training on their content; clustering stays DSP-only). Graceful-degrade if it
disappears. When built (slice ② below), un-strip in `fetchers.py`, store an
optional column, and correct CLAUDE.md rule 3 + the guardrail doc from
"removed" → "deprecated: capture as optional context, never ML, may vanish."

## The sequence (cheap → expensive)

**① F-v2c — fade + beat-grid** *(finishes the F-v2 frame-level pass; ~½ day)*.
Reallocated from the removed instrumentalness slot. Detect fade-in/fade-out by
thresholding the RMS envelope we already store, and overlay the beat grid (we
already compute beats) on the loudness curve. Reliability 🟢 (pure signal).
Deps: F-v2a. **Accept:** song page shows fade markers + beat ticks; synthetic-
tested; no re-download.

**② P — popularity context** *(small, foundational)*. Un-strip popularity;
store an optional per-track column; surface a "your taste vs. popularity" line
on `/analytics` (skew popular or obscure?) and expose it as a filterable axis
for ④. Reliability 🟢 (fetched, honestly labelled as such). Policy:
display/analysis only, never ML. Deps: none. Unblocks ④'s `target_popularity`.
**Accept:** popularity stored when present + absent-safe; a real "N% more
obscure than the corpus" line; the three docs corrected; synthetic-tested.

**③ F-v3 — structure timeline** *(the marquee; medium)*. A section-map ribbon
under the spectrogram + loudness curve: detected sections (librosa
recurrence/Laplacian on chroma+MFCC), repeated sections colour-matched, each
with its own loudness/tempo/key. Reliability 🟢 for **boundaries + repeats** —
we do NOT label "chorus/verse" (semantic → unreliable); honest "detected
sections." Deps: F-v2a (same page). Online-first + local backfill, no
re-download. **Accept:** real structure on real songs; backfill over the 117
corpus; synthetic-tested boundaries; the no-semantic-labels boundary documented.

**④ Epic G — the recommendation explorer** *(the capstone; biggest)*. Rebuild
Spotify's dead `/recommendations` as a tunable filter over OUR features: seed a
track (or set targets) → min/max/target on any perceptual feature + meter +
popularity → ranked matches from the cache (z-distance + cluster-aware).
Reliability 🟢 (filtering our own reliable features). **The biggest thesis
win** — proves the features are good enough to power reco-style retrieval. Deps:
perceptual marts ✓, clusters ✓, slice ② (for `target_popularity`). **Accept:**
a working `/recommend` surface with the tunables; deterministic + tested.

## After the audio work

**⑤ A3 — Ollama local LLM** *(optional epic; plan validated in §A3 above)*: $0
real LLM answers for `/ask` + `/classify` on the RTX 4070 Ti, guarded by the F0
golden evals (currently those surfaces run the deterministic fallback — no key).

**⑥ Polish:** DMARC `p=none` → `quarantine` → `reject` once reports are clean;
surface the loudness curve on `/analytics` too.

**Recommended order:** ① + ② as a quick foundational batch → ③ F-v3 (marquee) →
④ G (capstone) → ⑤ A3 → ⑥ polish. Reorder by appetite — ③ is independent of
① ②, so it can jump the queue if you want the visual payoff first. Every slice
holds the ground rules: bridge key, Parquet marts, synthetic tests, $0,
online-first + local backfill (no re-download).

---

# Vision C — the public era (specced 2026-07-11, owner's idea list)

**Context:** roadmap ①–⑥ is COMPLETE and live. The owner brought a 12-idea list
(public access, playlists, MPD, agentic chat, publication…); this section is
the audited spec + sequence. Two ideas were *already built* and become
enrich-not-build: ingestion progress UX (`GET /status` + dashboard poller with
bar/ETA/current-song, 2026-07-09) and the A3 local LLM (gemma4 live). Standing
constraint from 2026-07-11: **REAL data only** — no synthetic rows anywhere the
product measures or reports (SCALING.md decision note).

## Decisions (continue APP_SPEC numbering)

- **D-18 (owner, 2026-07-11): the corpus goes PUBLIC.** All corpus-level
  surfaces render without login: `/explore`, `/song/{id}` (incl. spectrogram,
  loudness curve, sections), `/recommend`, a new `/songs` catalog. Personal
  surfaces stay auth-gated (dashboard, /analytics personal overlays, archetype,
  /ask, /classify, /status). This **deliberately reverses** the 2026-07-09
  `/spectrogram` auth-gate: that gate closed an *enumeration oracle* on a
  private surface; a public catalog makes enumeration a feature. The corpus is
  the owner's own listening data, exposed by his explicit choice.
- **D-19 (owner): MPD is PARKED** — revisit after H/I/K ship. When un-parked,
  Epic J's shape is metadata-first (co-occurrence, embeddings, dbt-style
  modeling — see the saved references in §Epic J), **never** bulk audio
  acquisition. MPD is real data, so it is the legitimate future trigger for
  un-parking Spark (SCALING.md).
- **D-20 (owner): git history gets SCRUBBED (`git filter-repo`)** before the
  public flip — the dead rotated secret (2026-07-03) comes out of history.
  Cost accepted: commit hashes change; docs note the scrub date.
- **D-21: `llm_knowledge_base/` is EXCLUDED from the public repo** (synced
  course material — not ours to republish; provenance doc already says the
  canonical lives elsewhere). Replace with a pointer README at flip time.
- **D-22: audio acquisition stays yt-dlp, hardened — no source switch.**
  Residential IP + politeness limits + transient audio (D-15) + features-only
  retention is the defensible posture, bounded to tracks users actually bring.
  The quality work is **match hardening** (duration check vs Spotify
  `duration_ms`, official-audio preference, logged match confidence) — the real
  risk is wrong-version matches (live cuts, covers), not the source. Audited
  alternatives: iTunes 30s previews REJECTED (30s features are not comparable
  to full-track features — sections/arc/fades all break; a provenance-tier
  honesty problem); paid audio fails $0; user uploads legal but niche.

## Epic H — Public showcase mode ⭐ (build first)

The highest-leverage share-readiness item: converts the app from "5-seat gated
demo" into a public interactive showcase. The 5-seat Spotify allowlist keeps
gating only *personalization*.

- **H0 — guest rendering core.** Corpus routes stop redirecting anonymous
  visitors; view logic already takes population + optional user rows, so guests
  pass `user_rows=None` (no personal chips/dots/seeds). Auth-gate list stays
  explicit + tested.
- **H1 — `/songs` catalog.** Every cached track: name, artist, **popularity**,
  key features; server-side sort/filter (form-GET, no-JS house style); links to
  deep-dives. Authed extra: a "mine" filter (your ingested songs — the owner's
  "all your songs we've engineered" ask).
- **H2 — guest deep-dives + recommend.** `/song/{id}` and `/recommend` public
  (spectrogram gate reversal per D-18; seeds are corpus tracks so seeding works
  for guests too).
- **H3 — popularity on hover** (owner ask): `track_summary` + list-hover
  templates carry popularity.
- **H4 — UI cut-off sweep** (owner ask: "fields getting cut off"): Browser-pane
  audit at 375/768/1280px, fix every truncation found; live browser validation
  is the acceptance.
- **H5 — $0 always-up fallback.** A Cloudflare Worker on the zone catches
  origin-down (app off, on-demand) and serves a static "this demo runs
  on-demand — here's the case study + contact" page instead of a bare 502.
  Respects the on-demand decision; the shared link is never dead.
- **H6 — landing copy.** Explain the split: browse the corpus freely; login
  (pilot, 5 seats) personalizes.
- **H7 — guest demo persona (D-30, PULLED to Phase 1).** "View as guest" button
  → read-only session pre-loaded with the owner's taste snapshot
  (`snapshot_demo_profile.py`) → the full personalized experience without login.
  Read-only guard (no enqueue/downloads/Spotify calls); demo banner. The
  interview showpiece.

**Accept:** a logged-out browser can explore catalog → deep-dive → recommend on
the live domain; personal routes still redirect; guest paths tested; H5 page
renders when the app is stopped; all-green audits.

## Epic L — Publication (lite early, flip last)

- **L-lite (right after H):** dead-file sweep (verified-unused only) ·
  `docs/CASE_STUDY.md` — what we built, architecture, DSP/eval/RAG/local-LLM
  techniques, **and the Claude-harness methodology** (skills, memory,
  journals — the differentiating meta-story) · README rewritten for a public
  audience · how-to/quickstart guide.
- **L-flip (last):** gitleaks scan → KB extraction (D-21) → LICENSE (owner
  picks; MIT recommended for code) → `git filter-repo` scrub (D-20, fresh
  mirror clone, force-push, note the date) → flip public → verify clone+run
  from a clean machine POV.

## Epic I — Your library: playlists

New Spotify scopes (`playlist-read-private`, `playlist-read-collaborative`) →
re-consent; fetch playlists + tracks paginated; **per-user caps are
load-bearing** (a 2,000-track playlist at ~50 s/track is days on one worker):
default cap (e.g. 10 playlists / 500 tracks, config), **explicit per-playlist
"analyze this" button** (no auto-enqueue-everything), `/playlists` page showing
per-playlist coverage ("12/40 engineered"), `/status` enriched with a per-song
queue list + playlist attribution + "come back in ~X min" copy (the rest of the
owner's UX ask). Queue fairness noted: FIFO with caps first; revisit if
multi-user contention is real.

## Epic K — Talk to your library (evals first, journal #25)

**SUPERSEDED by the K0 plan — see §"Phase 4 — Epic K formal" (D-42…D-46),
the authoritative phasing (K1 chat → K2 tool-use → K3 bucketing → K4 upload →
K5/K6 gated docs).** This early sketch kept for the record; its honest-risk
note (gemma4 tool-calling may under-perform → hosted fallback optional)
carried into D-44.

## Epic J — MPD (PARKED, D-19) — the saved future plan

When revisited: **J0** license + download (~5.4 GB, AIcrowd; NEVER committed —
research-only license, `data/` gitignored) + a **systematic periodic intake
script** (owner ask: stage → validate → merge new data on demand) · **J1**
co-occurrence mart + track2vec playlist-context embeddings (real ML, zero
audio) · **J2** hybrid recommender (acoustic × co-occurrence) · **J3** Spark
un-parks on 1M real playlists. **Owner's saved references (emulate/bring in
at future date):**

- https://medium.com/inthepipeline/from-zero-to-dbt-how-to-analyze-and-build-data-models-from-spotifys-million-playlist-data-241c3d8c9b5d
- https://medium.com/inthepipeline/from-zero-to-dbt-part-2-modeling-spotifys-million-playlist-dataset-e62e350d9945
- https://docs.reccehq.com/ (dbt PR data-diff review)
- https://www.kaggle.com/datasets/himanshuwagh/spotify-million (mirror)

The dbt direction (modeling MPD in dbt + Recce for data-diff review) is noted
as the likely future transform framework evaluation when J un-parks — strongly
portfolio-relevant.

## Epic M — Tester lifecycle & notifications (PARKED 2026-07-11)

> **PARKED by owner the same day it was specced** — revisit ONLY if we get
> *materially* more users AND a paid email/Exchange account. Rationale: the
> value (auto-email "your analysis is ready") scales with user count, but the
> Spotify dev-mode **5-seat cap** blocks user growth (extended quota needs a
> registered business ≥250K MAU — off the table), so M would be a notification
> system for an audience that can't grow. The manual runbook (owner runs
> `train_clusters.py` + texts the tester) fully covers ≤5 testers. Spec kept
> below for when the triggers flip. **The one durable takeaway:** M3's email
> dependency (Brevo + DKIM, D-23) is recorded so a future build starts there.

Automate the good-tester-experience runbook: on login detect new songs + show
ETA (mostly EXISTS), auto-retrain when a batch finishes, and email the tester
"your analysis is ready." **Audit finding — this is three very different costs,
and "another worker per login" is NOT the shape:** detection is already
login-triggered and one FIFO worker already has a post-drain hook. Build the
delta, extend the one worker — don't spawn more (journal #23 lock).

**Decisions:**
- **D-23: outbound email = a transactional relay (Brevo free 300/day) + domain
  DKIM in Cloudflare.** REQUIRED because DMARC is now `p=quarantine` — an
  un-aligned send spams the tester. The relay API key lives in the gitignored
  `.env` (this is NOT a Spotify secret — the PKCE-no-secret ground rule is
  about Spotify auth and is unaffected). **M3 depends on the send-as-the-domain
  setup** (`vercilloanalytics-domain-setup` memory) being done first.
- **D-24: add the `user-read-email` scope → testers RE-CONSENT.** Store an
  email ONLY with an explicit opt-in ("email me when my analysis is ready"
  checkbox); one email per batch; a `notifications` table for idempotency
  (never double-send). /privacy updated. CASL-clean (owner is in Canada).
- **D-25: one worker, more hooks — not many.** Per-user batch completion is
  tracked via a session→track-set record; the existing single-instance worker
  drains and, on settle-to-zero-for-that-set, runs retrain + sends pending
  notifications. Failure-safe: an email or retrain error logs+continues, never
  crashes the drain (the journal-#22 poll-loop guard pattern).

**Slices (cheap → expensive):**
- **M1 — copy only, no email:** dashboard/`/status` says "X new songs detected ·
  ~Y min left" (enhances the existing poller). Trivial.
- **M2 — auto-retrain, no email:** extend the worker post-drain hook to retrain
  clusters when new tracks landed (debounced to queue-settle, idempotent model
  versioning, guarded). Removes the manual `train_clusters.py` step. Touches the
  worker → do it when NOT mid-trial.
- **M3 — the notification subsystem:** Brevo+DKIM (owner DNS, D-23) · new scope +
  consent checkbox + email storage (D-24) · per-user batch tracking + a
  `notifications` table (D-25) · an "analysis ready" template · failure-safe
  send · tests against a MOCK relay (synthetic — code-correctness, never a real
  send in CI). Evals/tests are the acceptance; a real send to the owner's own
  address is the live proof.

**Sequence:** slot AFTER Epic H (public showcase is the sharing priority). M1 can
land anytime (trivial copy). M2 is cheap but worker-touching — between trials.
M3 waits on the outbound-email groundwork. **For the CURRENT trial: the manual
runbook stands — do NOT hot-patch a live drain.**

## Pilot trial — T0 OPENS NOW (2026-07-11, owner decision)

**2/5 Spotify dev-mode seats are filled** (the first pilot user added 07-09, the second 07-10)
and the trial starts **immediately — first coordinated window the weekend of
2026-07-11/12**, deliberately BEFORE Epic H: real tester feedback steers H's
copy/polish, and the pilot flow is already proven live (52 s queued→done,
2026-07-09). The experience is gated on ONE thing: the app must be RUNNING
(on-demand hosting — a dark app 502s the whole domain).

**Per-tester window protocol (owner runbook):**
1. `start_app.bat` → confirm green (`status_app.bat` / app-verify).
2. Invite the tester NOW: "log in, watch it start, come back in ~an hour."
3. What they get: instant top-tracks dashboard (metadata + any cache overlap);
   everything else auto-queues at ~50 s/track with the live progress bar/ETA —
   **durable queue**, so leaving and returning later is the designed path;
   typical library ≈ 1–1.5 h to full coverage; later visits instant.
4. Stagger testers when possible (single FIFO worker: two ~100-track libraries
   at once ≈ ~3 h combined; ETA stays honest either way).
5. After their drain: `uv run python scripts/train_clusters.py` once — new
   tracks reach analytics instantly via online assignment, but only a retrain
   places them as dots on the acoustic map.
6. `stop_app.bat` to close the window (auto cache backup — their extraction
   hours are the asset, D-17).

**Expectation to set with testers:** analysis covers their TOP tracks (3 time
ranges) — playlists arrive with Epic I; a few obscure tracks may honestly fail
matching (dead-letter, count shown). Collect their confusions verbatim — that
list becomes H4/H6 input.

## The sequence (owner-approved 2026-07-11)

**H (public showcase) → L-lite (case study + README) → I (playlists) → K
(agentic chat) → L-flip (scrub + public GitHub)** · J parked · **M parked**
(revisit only with materially more users + paid email) · **pilot trial runs
throughout, starting T0 = 2026-07-11/12.** Every slice holds
the ground rules: bridge key, Parquet, PKCE-no-secret, synthetic tests
(code-correctness only — product data stays REAL), $0, evals before LLM
surfaces, live browser validation to close every build.

---

# Vision D — feature roadmap batch 2 (owner list 2026-07-11, post-pilot)

The owner's 16-item list, audited. **Most of it is already specced** — this
section adds the genuinely new work (2 epics + 1 bug), reshapes MPD/Spark from
PARKED to ACTIVE (as **metadata-only**, un-parking Spark), and sets an
interleaved sequence.

## Where each of the 16 items lives

| # | Item | Home | Status |
|---|---|---|---|
| 1 | Filter all songs vs your features / public access | **Epic H** | specced |
| 2 | Brainstorm reliable audio source | **D-22 + Epic O** | decided: harden yt-dlp, no source switch |
| 3 | What are all the taste archetypes | **Epic N** (new) | NEW |
| 4 | Popularity on hover | **H3** | specced (Phase 1) |
| 5 | All songs with audio features | **H1** (`/songs`) | specced |
| 6 | All your engineered/ingested songs | **H1** "mine" filter | specced |
| 7 | Playlists + ingested/engineered status | **Epic I** | specced |
| 8 | MPD for constant training data | **Epic J** (reshaped) | metadata-only, un-parked |
| 9 | Ollama talk-to-songs + bucketing | **Epic K** | specced |
| 10 | Ingestion progress / when to come back | **exists** (`/status`) + Epic I | enrich |
| 11 | UI polish, fields cut off | **H4** | specced (Phase 1) |
| 12 | Cleanup + how-to + portfolio case study | **Epic L-lite** | specced |
| 13 | Push to public GitHub | **Epic L-flip** | specced |
| 14 | Explain σ-shift / std dev to users | **Epic N** (new) | NEW |
| 15 | Remove duplicate songs + methodology | **Epic O** (new) | NEW |
| 16 | Recommend-seed targets don't update on new seed | **Bug B1** (new) | NEW |

## Decisions (continue numbering)

- **D-26: MPD is METADATA-ONLY (owner, 2026-07-11) — affirms D-19, does NOT
  reverse it.** No YouTube audio acquisition off MPD, ever. MPD gives real
  *behavioral* signal (playlist co-occurrence, embeddings); our *acoustic*
  features stay bounded to user-brought tracks (159+). Honest limitation
  documented in the UI: hybrid acoustic×co-occurrence reco is strongest on the
  **overlap** (MPD tracks we also have audio for); pure co-occurrence spans all
  MPD tracks, pure acoustic spans ours.
- **D-27: Spark UN-PARKS for the MPD metadata layer — the real-data trigger has
  fired.** Spark is the right tool for 66M playlist-track rows (co-occurrence,
  track2vec, dedup, aggregation). It is the **WRONG** tool for audio extraction
  (I/O-bound download = the existing queue+workers); **Spark never touches the
  download path.** This split IS the portfolio point (right tool per stage).
  No synthetic volume — Spark runs on REAL 66M MPD rows (honors the real-data
  vision; [[real-data-only-no-synthetic-benchmarks]]).
- **D-28: dedup is a FLAG + an acquisition guard, never a second ID.** Ground
  rule #1 holds — `spotify_track_id` stays THE bridge key. Dedup detects
  near-duplicates (same name+artist+~duration, or audio-feature near-identity)
  and (a) flags them for display/analysis, (b) skips re-downloading audio for a
  track whose twin is already cached (efficiency), (c) adds a warehouse-audit
  `DUPLICATE_TRACKS` check. It does NOT mint a canonical-id join key.
- **D-29: sequence = INTERLEAVE (owner):** Phase 1 bugs + quick wins → Phase 2
  MPD/Spark (data-platform depth) → Phase 3 public showcase + GitHub publish.
- **D-30: guest demo persona (owner, 2026-07-11) — the interview showpiece.** A
  "View as guest" button loads a READ-ONLY session pre-populated with the
  OWNER's taste snapshot, so anyone (interviewer) sees the FULL personalized
  experience — dashboard, archetype, drift, acoustic map — with no login and no
  5-seat gate. Snapshot captured by `scripts/snapshot_demo_profile.py` (owner
  runs it while logged in — his `range_ids` + top artists → a stored demo
  profile; refreshable), so guests need no live Spotify token (his tracks are
  cached). Guest session is strictly read-only: no enqueue, no downloads, no
  Spotify calls; a banner reads "Demo view — Jordan's account; log in for your
  own." Intentionally exposes the owner's personal profile publicly (his
  explicit ask, consistent with D-18). Depends on H0 (guest rendering core) →
  pulls a slice of Epic H forward into Phase 1.
- **D-31: drop the "Taste Pilot" sub-label (owner) — top-left = "Vercillo
  Analytics" only.** The owner read the intentional "taste/test pilot" pun as a
  typo; a *perceived* typo hurts a portfolio more than a lost pun helps, and the
  bare brand is cleanest for an interview audience. Trivial Phase 1 edit (nav +
  `<title>` templates).

## Epic N — Explainability & legibility (NEW, Phase 1)

Make the analytics legible to non-experts — a genuine product/DS-communication
portfolio signal.
- **N1 — stats explainer** (item 14): plain-language glossary + inline "how to
  read this" for **σ / standard deviation / RMS σ-shift / percentile** wherever
  they appear (/analytics signature, drift, /explore chips). E.g. "σ = standard
  deviation — how far from typical; ±1σ ≈ more unusual than ~68% of tracks."
  Deterministic, no LLM. Tooltips + one expandable methodology note.
- **N2 — archetype taxonomy** (item 3): a page/section listing all **12
  archetypes** — "The {motion} {breadth}", motion ∈ {Anchored, Drifting,
  Roaming, Shape-shifting} (D-9 σ-bands) × breadth ∈ {Loyalist, Dualist,
  Eclectic} — each with its plain-language definition + the threshold that
  earns it, and "you are here" highlighted for the logged-in user. Reads
  straight from `archetype.py` (single source of truth — no drift).

**Accept:** every σ/percentile on the site has a hover/why; the 12-archetype
map renders with the user's cell marked; deterministic + tested.

## Epic O — Dedup & acquisition quality (NEW, Phase 1)

Items 2 + 15 — data-quality that becomes load-bearing before any scale work.
- **O1 — dedup** (D-28): a near-duplicate detector (name+artist normalized +
  duration window, with audio-feature cosine as a tiebreak when both are
  cached) → a `duplicate_of` FLAG (display/analysis only, NOT a join key) +
  intake guard (don't re-download a twin) + warehouse-audit `DUPLICATE_TRACKS`.
- **O2 — acquisition-match hardening** (D-22, brainstorm result): the audio
  brainstorm's honest answer is *harden matching, don't switch source* —
  duration check vs Spotify `duration_ms`, official-audio preference, logged
  **match confidence**; the real risk is wrong-version matches (live/cover),
  not yt-dlp itself. 30s previews stay REJECTED (feature-comparability). This
  matters more as the corpus grows via real users.

**Accept:** the DUPLICATE_TRACKS audit flags known dupes; a re-ingest of a twin
is skipped with a logged reason; match-confidence is recorded per extraction.

### O1 — READY-TO-EXECUTE plan (data-platform-expert, 2026-07-12)

Consulted + validated on the real corpus during the 2026-07-12 orchestrated
session; **prototyped detector found 10 genuine dupe clusters** in `dim_tracks`
(Muse pairs, Linkin Park "In the End" 216800 vs 216880 ms, Green Day "Holiday")
— so `DUPLICATE_TRACKS` will read **true** on today's corpus, correctly (advisory
WARNING, 0 errors; same severity class as AUDIO_ORPHANS). Deferred from the
2026-07-12 session (large slice, budget) — execute as ONE focused pass.

- **NEW `src/store/dedup.py`** — pure, **stdlib-only** (so the uv-isolated audit
  can `exec_module` it): `normalize_title` (strip remaster/live/feat/parenthetical/
  diacritics via a " - "/"(...)" gate — only qualifiers, never plain words),
  `normalize_artist` (conservative — no multi-artist split), `DedupRecord`/
  `DuplicateCluster` dataclasses, `find_duplicate_clusters` (bucket by
  (title,artist) → union-find within a duration window; cosine as a **reject-only**
  tiebreak when both cached), `duplicate_of_map`. **Precision-biased** (a false
  positive wrongly skips a real download). Constants `DEFAULT_DURATION_WINDOW_MS=7000`,
  `DEFAULT_COSINE_MIN=0.95` — corpus-tunable (journal #19/#24).
- **`models.py`** — 2 nullable cols on `TrackMeta`: `duration_ms` (fetched
  context, dedup window) + `duplicate_of` (**soft ref to a spotify_track_id —
  NOT a PK/FK, nothing joins on it**; D-28 / ground rule #1).
- **`cache.py`** — `_ADDED_COLUMNS["track_meta"]` += both (forward-only migration
  #journal-18); `remember_meta` threads `duration_ms` preserve-if-absent (like
  popularity, never touches `duplicate_of`); methods `find_cached_twin`,
  `resolve_duplicate`/`_resolve_as_duplicate` (flag + job done, NO re-download),
  `_guard_cached_twins`, `duplicate_flags`, `refresh_duplicate_flags` (cosine
  refines the display flag where both cached), `_dedup_vectors` (z-scored like
  `similar()`). **enqueue intake guard**: drop misses whose twin is already
  cached, before the (unchanged) queue loop.
- **`extractor.py`** — post-claim guard in `extract_one`: `find_cached_twin` →
  `resolve_duplicate` + return (catches the both-new race; best-effort, never raises).
- **audit** `check_duplicates` (importlib-load dedup.py by path, mirrors
  `check_marts`) → `DUPLICATE_TRACKS` flag over `dim_tracks`; wire into `main()`.
- **NEW `scripts/refresh_dedup.py`** (mirror the backfills) + worker post-drain
  hook (`cache.refresh_duplicate_flags()` next to `rebuild_marts`).
- **Feeders (cross-domain, small):** `app.py` `meta_items` += `duration_ms`
  (`fetch_top_tracks` returns it); `seed_cache.py` same; dashboard "N of M
  analyzed" resolves a guarded twin through its canonical (~6 lines, cosmetic).
- **Tests (~10–12, synthetic):** `test_dedup.py` (normalization, clustering
  window/artist gates, canonical preference, cosine reject) + `test_store.py`
  (enqueue guard idempotent + bridge-key-untouched, extract-time race, no-false-
  guard, refresh self-heal) + an audit test.
- **Invariant self-audit (expert-confirmed):** bridge key SAFE (soft ref, no
  join); idempotency SAFE (guard before queue loop, done never re-selected);
  stranding SELF-HEALING (twin re-queues if canonical ever vanishes); pre-download
  guards are **metadata-only by necessity** (can't hear a track before downloading
  it) — cosine only refines the display flag. **Pruning dupes is a separate,
  IRREVERSIBLE owner call (D-28 = flag-not-delete) — escalate, never auto-delete.**

## Epic J — MPD (RESHAPED: metadata-only, ACTIVE, Phase 2)

Un-parked as metadata-only (D-26) + Spark un-park (D-27). The owner's
"systematic local script" = an MPD **metadata** ETL driver (no audio).
- **J0 — intake:** license + download (~5.4 GB, AIcrowd; NEVER committed —
  research license, `data/` gitignored) + `scripts/mpd_intake.py` (owner runs
  locally; stages an MPD slice → validate → merge, repeatable + idempotent).
- **J1 — Spark metadata ETL:** playlists / tracks / playlist_tracks staged
  (~66M rows) → **dedup (Epic O)** → **co-occurrence mart** (track-track
  co-occurrence counts) + **track2vec** (playlists as sequences → skip-gram →
  track embeddings). Parquet, hash-bucket partitioned on the bridge key.
- **J2 — hybrid recommender:** acoustic (our z-distance) × co-occurrence (MPD
  embeddings) combined on the overlap; graceful degradation to whichever
  single signal a track has (D-26 honesty).
- **J3 — Spark-at-scale proof:** run J1 on the REAL 66M rows in Spark local
  mode (partitioned slices if RAM-bound), benchmark throughput + the
  partitioning story → the honest "at scale on real data" artifact SCALING.md
  promised. No synthetic rows.
- The saved dbt/Recce references (§Epic J parked block above) inform J1's
  modeling; evaluating dbt as the transform framework is a J-stretch.

**Accept:** `mpd_intake.py` loads a slice end-to-end; co-occurrence + embeddings
marts build via Spark on real rows; hybrid reco returns sensible neighbors on
the overlap; parity/quality tested on a small REAL fixture slice (never
synthetic); benchmark documented.

## Bug B1 — recommend-seed targets don't refresh (Phase 1)

Item 16: in `/recommend` seed mode, selecting a NEW seed song doesn't update the
min/target/max tunables (they keep the previous fill or stay blank). Repro +
root-cause first (likely: the target inputs retain prior submitted values over
the new seed's server-side fill, or the seed change doesn't re-trigger
`seed_targets`). Fix so a new seed re-derives + repopulates every visible target;
regression test on the seed→targets mapping.

- **D-75 — the goal is a WORKPLACE DEMO; Phase 5 and the ML track are declined,
  2026-08-12.** The owner reframed the project: *"how can we get this up and
  running to show people at my current work what I've built with AI. That is the
  goal."* Three consults (ui-ux · data-platform · agile-coach) independently
  concluded the blocker is DISCOVERABILITY, not capability — the landing page's
  primary call was a login colleagues cannot use, the logged-out nav offered
  `Library` and an internal ops `Queue`, and the strongest artifact on the site
  (83 measured features per track) sat three clicks deep with nothing pointing
  at it. **Declined against this goal:** Phase 5 AcousticBrainz in full (7
  sessions and 3 owner gates — a large manual dump download, ~2 h of listening
  adjudication, a sign-off — to produce an external-validation coverage number
  no colleague will ask for), the ML track (parked by the owner; the binding
  constraint was measured as LABEL SUPPLY, not modelling), and with them MPD,
  K4, K5/K6, Epic M, instrumentalness and Spark-at-scale. **Reversible**: if the
  goal returns to the DE-portfolio target, `PHASE5_AB_SPEC.md` is intact and
  J0a's 100% ISRC supply still stands. **Not declined**, because they serve the
  demo directly: surfacing what the corpus already holds (`/eras` shipped;
  `fact_section` at 9,129 rows and a provenance/reliability page remain), and
  the non-code half — the click script, the pre-demo checklist, seating a
  colleague so they see their OWN library.

- **D-76 — Phase 2 is ratified as a PLATFORM phase, not a scale phase,
  2026-08-13** (orchestrated grill, 5 expert consults, all figures live-probed
  this session). The owner proposed nine items; the grill kept the intent of
  all nine and replaced the mechanism of four. Ratified shape: **S0 leak fix →
  S1 contract → S2 BI serving → S3 reliability+SLOs → S4 `/platform` → S5 label
  supply → S6 copy+freshness → S7 harness repo**, ~11 sessions. Every one of
  the owner's stated wants is reachable **without MPD, without a repo split, and
  without a million tracks**.

- **D-77 — the million-track gate is REPLACED by a measured gate (owner,
  2026-08-13).** As proposed, agentic + ML work was blocked behind an
  acquisition target costing, on measured rates: **170 days of continuous CPU**
  for 1M DSP tracks (14.7 s/track p50, n=1,879; 2.8 years at 4 h/day), **~492 GB
  on disk** and **5.76 TB of YouTube egress** (502.9 KB/track live-probed), or
  **118 days of continuous GPU** for LLM playlist classification (benchmarked
  live at 354 playlists/hr on 66-track inputs; 3 concurrent workers buy +6%,
  the GPU is already saturated). Worse, the gate **does not unblock what it
  gates**: session 73 measured the ML constraint as LABEL SUPPLY (29 playlists,
  93 obscure-stratum seeds), and a million unlabelled tracks adds zero labels.
  It also silently contained an uncosted re-platform — `all_features()` is
  10,956 bytes/track live-probed → **11 GB RAM and 11.2 min per call at 1M**;
  mart rebuild → 32.7 min; similarity's `math.dist` scan → **~4 s/query**. The
  measured serving ceiling is **~15k tracks**, i.e. 7.8× headroom, not 523×.
  **Replaced by:** the ML revival gates on obscure-stratum seed count above a
  pre-registered N with a pre-registered recall bar. Agentic work starts now.

- **D-78 — MPD stays OFF the critical path pending the owner's approval
  document (owner: "not certain, need to check", 2026-08-13).** The owner
  believes he holds Spotify approval; the repo has twice concluded the MPD is
  licence-blocked. **Research consult verified a third time**, verbatim: the
  AIcrowd grant is use *"solely as required to prepare your Challenge Result"*,
  *"All other uses of Spotify Data are strictly prohibited"*, with an explicit
  ban on *"make available"* and §9 deletion at Spotify's sole discretion;
  AIcrowd's page now directs applicants to Spotify Research. **The open
  possibility:** if the owner holds a **bilateral Spotify Research agreement**,
  the AIcrowd rules are not his licence and every prior conclusion here is being
  applied to the wrong document. No public template exists — unresolvable
  without the paperwork. **Working assumption until the clause can be quoted:
  download-access-only; no MPD intake.** Two facts that survive *any* licence
  answer and are recorded here for the first time: MPD covers **US users only**
  and **excludes EU residents entirely** (2017 GDPR carve-out), frozen
  Jan-2010→Nov-2017 — so "all genres, eras and popularity" argues *against* MPD
  as the source, playlist inclusion being itself a popularity filter. Ceiling
  benefit if it were free and clear: obscure stratum 93 → ~211 seeds, a **2.3×**.
  **Also flagged, independent of licence:** Developer Terms §IV.2.a.i bars
  *"using the Spotify Platform or any Spotify Content to train a machine
  learning or AI model"* — if MPD is Spotify Content, an MPD-trained recommender
  is barred regardless. Re-verify that definition before any reversal.

- **D-79 — the privacy scrub is re-axed from NAMES to OWNERSHIP, and a live
  promise-breaking exposure is fixed first (owner: "fix it first", 2026-08-13).**
  **The bug, verified four ways this session:** `privacy.html:19` promises "never
  written to a database", while every authed `/dashboard` load runs
  `remember_meta()` + `enqueue()` (`app.py:359-360`) persisting 150 track and
  artist names into the shared corpus, and `remember_artists()` (`:456`).
  `/library` is public by design and `/queue` is public with a 30-second
  `meta refresh` rendering `r.name`/`r.artist` in worker FIFO order — so a pilot
  colleague's top tracks enter a self-refreshing public page, correlatable by
  anyone who knows they just logged in. Two further false claims: "Audio is never
  stored or served" (vs `GET /audio/{track_id}`, which `song.html:133` describes
  as "we host this file") and `index.html:72` "we never trigger downloads"
  (logging in is what triggers them). **Root cause is the known second-encoding
  failure mode** — `privacy.html` is a hand-typed copy of the retention rules;
  the one line already derived (`scopes` ← `config.SCOPES`) is the only one that
  did not drift. **Why the owner's ask is re-axed:** a global name scrub was
  inventoried route-by-route and leaves only `/eras`, one histogram and
  `/analytics` — a statistics demo, and it deletes the click-through-to-source
  provenance that is the site's strongest credibility artifact. The real axis is
  **ownership**: the owner's own data by name is consented; another person's is
  not. The guest/viewer split is a *capability* split and cannot express this,
  because the data layer has no owner column. **Fix = `corpus_source` on the
  METADATA writers** — the same column C0 specifies for ListenBrainz, applied to
  people instead of Spark, which is the argument for pulling C0 forward.

- **D-80 — "scrub the thinking" means PRODUCT COPY ONLY; the engineering record
  is kept and promoted (owner, 2026-08-13).** The sorting rule, reusable by
  anyone later: **keep sentences about the data's limits; cut sentences about
  the project's construction.** CUT: the four visitor-facing empty states that
  print `uv run python scripts/...` on a public URL, the `/eras` design-diary
  paragraph, the footer's "the bridge key is the feature store". KEEP VERBATIM:
  "Features withheld — source not verified", the no-chorus/verse honesty line,
  `/eras`' "what this is and what it isn't" — cutting these makes the product
  *worse* and is the change a technical reviewer punishes. DO NOT TOUCH the
  Jinja `{# … #}` comments; they never render. The decision log, journal of
  reversals and quality ledger stay and get **promoted** (E2, the case study) —
  a decision log with the reversals removed reads as marketing.

- **D-81 — Power BI is served by a DERIVED DuckDB file; the ERD is GENERATED,
  never auto-detected, 2026-08-13.** ADR-006 forbids **CSV as a persistence
  format**; a rebuildable query engine over the same Parquet **extends** it, so
  this is written as **ADR-007** rather than assumed. Precedent already in-tree:
  `warehouse_agent.py:140-167` already stands DuckDB over the modeled Parquet
  dir, and `duckdb>=1.1.0` is already a dependency. Postgres is rejected — it is
  the only DirectQuery option and needs a 24/7 daemon on a deliberately 0/7
  machine. **Auto-detect is rejected on evidence, not taste:** live probe found
  a **fan trap** (mean `loudness_db` −13.451 track-weighted vs −17.395
  section-weighted, 3.94 dB apart on the same-named measure, because both fact
  grains hang off `dim_tracks` on one key — and PBI relationships are
  single-column, so `fact_section` cannot relate on its composite PK); **four
  relationships orphaned by design** (`duplicate_flags.duplicate_id` →
  `dim_tracks` is **0 of 172 present**, twins being excluded from
  `canonical_ids()` by construction; `primary_artist_id` has 55 missing, which
  would silently drop 55 tracks from every artist-sliced visual); a **hidden
  M:N** (`artist_names` comma-joined, 261 of 1,913 multi-artist); and two
  non-conformed artist dimensions, neither a subset of the other. An
  auto-generator emits four broken FKs; a human declares them **unenforced with
  a required reason**, and that distinction IS the deliverable. Dictionary is
  ~40% built already (83 raw-feature + 15 catalog + 93 gold column descriptions
  exist); what is missing is **table-level** metadata and **declared**
  relationships. Contract lives at `contracts/warehouse.yml`; a 27th audit flag
  `CONTRACT_DRIFT` asserts it matches disk *and* that each unenforced
  relationship is still orphaned for its stated reason.

- **D-82 — the private `audio_data_mart` repo is DECLINED; only the harness
  extraction survives the split, 2026-08-13.** Live-probed: `.git` is **26 MB**
  against `data/` at **985 MB** — the pipeline is **1/38th the size of one
  snapshot of its own output**. `feature_cache.db` grows at 11.4 KB/track, so it
  becomes **uncommittable at ~8,800 tracks** against GitHub's 100 MB per-file
  block — 4.6× the current corpus and **0.9% of the way to the stated goal**.
  Parquet is compressed binary, so every rebuild is a fresh blob with zero delta
  compression, and marts rebuild after every drain; LFS versions each rebuild
  too and its free tier is exhausted in about a week. It would also **fail
  open**: `test_docs_freshness.py:71` `pytest.skip`s when `data/feature_cache.db`
  is absent, so the test written to stop README numbers rotting becomes a no-op
  while CI stays green; `test_dedup_golden.py:137` shares the coupling, and the
  26-flag audit resolves paths from the repo root. `gh repo view` confirms this
  repo is **already PUBLIC**, so moving data out unpublishes nothing.
  `export_gold()` run twice into two temp dirs produced **3/3 byte-identical
  sha256** this session — the data is provably rebuildable, and committing it
  asserts the opposite. **What survives:** `vercillo_analytics` as a
  shared-HARNESS repo (= Track E1, no data). **What replaces the rest:** the
  derived DuckDB file (D-81) for connectability, `backup_cache.py` to a private
  bucket for durability, `staging/snapshot_date=…` per `docs/SCALING.md` for
  versioning, and `built_by_commit` stamped into every mart so a rebuild can
  name the pipeline SHA that produced it.

- **D-83 — SLAs are FRESHNESS/QUALITY SLOs; there is NO availability SLO,
  2026-08-13.** An availability promise on a deliberately on-demand host
  measures the owner's laptop habits with a stopwatch. Five measurable SLOs, all
  live-probed today: **quality** 26/26 warehouse flags FALSE per commit (exists;
  only new work is recording it per commit for a trend); **extraction success**
  rolling-30-day ≥85%, currently **89.0%** (2,003/2,251) and surfaced nowhere;
  **freshness** every mart ≤24 h after the last drain — **only 1 of 16 marts
  carries `built_at_utc` today**, and the existing checks are *agreement*-based,
  so two planes can agree while both are a month old; **latency** enqueue→
  analysed p95 ≤60 s while a worker runs — **not computable today**, the only
  available pair gives p50 942.8 s because it includes queue wait, i.e. the
  metric on hand is wrong by **64×**, fixed by one forward-only `started_at`
  column; **reproducibility** byte-identical gold rebuild, verified 3/3 this
  session but asserted by nothing.

- **D-84 — LLM playlist classification is DECLINED as specified; it inverts a
  repo-wide invariant and loses to a free baseline where it matters,
  2026-08-13.** Benchmarked live on the RTX 4070 Ti at MPD's real shape:
  **354 playlists/hr → 118 days** for 1M; `num_predict=256` returned **0/5
  usable at 33 s each** (the thinking model burns the budget and returns empty)
  — and unlike the chat surface, a batch labeller has **no D-5 fallback**, so
  that is a silent 0%-yield run costing ~46 h before anyone notices.
  `qwen3:8b`, the injection-GATED tools model, **timed out past 300 s and cannot
  do the job**, so the classifier would run on `gemma4:e4b` — the model
  `config.py` notes "OBEYS token-injections" — fed 1M attacker-authored playlist
  titles. **The structural argument:** the LLM's only real edge is playlists
  with uninformative titles and artists Spotify does not know — the obscure
  tail — which is exactly where a 4B local model knows least, its genre priors
  being web text about popular artists. **Label quality is highest precisely
  where it is needed least.** The free baseline already exists (`dim_artists`
  genres via `artist_rollup`; a 66M-row majority vote in DuckDB is minutes).
  Genre is also not a clean target — live probe: **900 artists · 468 (52%) with
  any genre · 231 distinct strings · 84 (36%) singletons · median 1 genre**, so
  macro-F1 over 231 classes is noise. **And the invariant:** across every LLM
  surface here, canonical names are DERIVED FROM MEASUREMENTS and the model only
  writes prose around them (`classify()`'s docstring: the model "may not rebrand
  the listener"). An LLM-assigned genre would be the first model-generated
  string to become a canonical, joinable dimension value. **If ever revisited,
  the gate is a κ pre-test:** 30 playlists labelled twice on different days
  against a closed 12–20 class taxonomy, **Cohen's κ ≥ 0.6 or stop** — one hour
  that can save 118 days.

- **D-85 — the genuinely new agentic work is OBSERVABILITY, not a batch loop,
  2026-08-13.** A `for` loop over an LLM is not an agent, and the real agent
  already ships (MCP server over gold; depth-3 tool loop over five semantic
  marts; pinned schema card; SELECT-only guard; 5 s watchdog; one corrective
  retry on citation failure; honest degradation with the transcript preserved;
  a binary never-averaged injection gate). Two items, both reading data already
  being written: **(1) `/chat-quality`** — the tool loop already preserves
  `transcript`, `raw`, `depth` and tags `tool_loop_degraded`, and **nothing
  reads it**; "here is my agent's degradation rate and the queries that cause
  it" is Track A's discipline applied to the agent. **(2) Two verified injection
  holes, true today:** `ChatDataTools.render_result()` does **not** call
  `_neutralize` (the SQL RESULT block feeds attacker-reachable names straight
  back to the model, defended today only by contract prose), and
  `src/agent/mcp_server.py` has **zero** neutralization and **zero** injection
  eval while exposing `query_warehouse` at `max_rows=200`. Grow `injection_v1`
  5 → 12, binary or the gate fails. Also standing: the golden eval harness, the
  cluster-description grader and the injection gate are all built and **rendered
  nowhere** — surfacing the injection gate's pass/fail alone is a stronger
  artifact than any new chart.

- **D-86 — public user-created playlists ARE readable; the documented restriction
  is EDITORIAL-ONLY. Reverses the premise S5 was built on, 2026-08-14.** Probed
  twice on the owner's dev-mode PKCE token: a stranger's public playlist
  (`3lVzlSt4PkFeBkot8DMlTZ`, owner `ordago13`, 471 tracks) returns metadata AND
  items, paging to `offset=400` with `next=True`; the editorial
  `37i9dQZF1DXcBWIGoYBM5M` **404s** on items. The reference page still says
  *"only accessible for playlists owned by the current user or playlists the user
  is a collaborator of"* — **the docs are wrong for user-created playlists.**
  `GET /users/{id}/playlists` IS genuinely removed, so a stranger's playlists
  cannot be ENUMERATED; but any playlist whose id you hold can be READ, which is
  exactly what a paste-a-URL box needs. Correction written into
  `docs/SPOTIFY_API_RESEARCH.md` §2 **beside** the wrong paragraph, not over it
  (journal #61 class — the record of an aged premise is only legible next to the
  premise). **Re-probe before relying on it:** one account, one day, dev mode; if
  Spotify enforces what it documents, URL import dies as a mid-walk 404, which
  the driver handles as a stall rather than a crash.

- **D-87 — no playlist size cap; the growth problem is SOURCE, not the driver
  (owner ruling + measurement, 2026-08-14).** Owner: *"There should be no cap.
  Allow users to upload and extract ANY playlist no matter the size, just in
  chunks."* Recorded because it was nearly mis-implemented: `PLAYLIST_IMPORT_CAP
  = 50` is a **per-click chunk size**, not a size limit (skip-then-cap page-by-
  page walking with a resume offset derived from `len(known)`), and
  `MAX_CURATED_PLAYLIST = 200` is an **eval** filter in `model_eval.py`, unrelated
  to ingestion. The two were conflated in-session and must not be again.
  **The measurement that reorders the work:** the owner's account holds **97
  playlists**, `fetch_user_playlists` returns **50** (`limit=50`, no paging loop),
  so **40 importable playlists / 1,580 memberships are invisible** — and a direct
  POST for one fails the membership gate with "That playlist isn't one you own",
  a false accusation. One paging loop is the cheapest growth lever available.
  Also corrected: the "309 unanalysed playlist tracks / 76 free minutes" claim
  made earlier in the session is **wrong** — they are **176 dead-lettered + 133
  dedup twins, ZERO queueable**. The twins are covered by their canonical and
  should render as such, not as pending work.

- **D-88 — the import→extraction coupling is unbounded once a human stops
  clicking, 2026-08-14.** `app.py:1667` enqueues in the same request as the
  import; there is no split. The 50-track cap is the **only** governor, and it
  governs by requiring a click. At the measured importable-playlist size (50.4
  tracks) and intra-library overlap (18.4%), **500 playlists = ~20,563 distinct
  tracks = 84 h continuous / ~95–100 h with the 11% retry tax = 21–25 days at the
  owner's 4 h/day duty cycle**, 10.3 GB, corpus 22,528 = **1.5× the serving
  ceiling**. Curated public playlists (~100 tracks) make it 167 h and 2.8×.
  **Therefore any automatic driver MUST replace the cap with a queue-depth water
  mark** — one chunk per 30 s poll enqueues 100 tracks/min against a **4.08
  tracks/min** drain, a **24.5× runaway**. **Corpus target: 8,000 analysed, with
  a mandatory stop-and-measure at 4,000.** 15k is not a target but a wall: mart
  rebuild reaches 29.4 s there, which IS the poll interval, so the worker stops
  draining while it rebuilds. Own library supplies at most ~1,150–1,400 of the
  6,035 needed — the target is unreachable without D-86's source expansion, and
  that dependency is stated rather than hidden.
  **Unresolved, and it gates the spend:** the consult measured `all_features()`
  at 0.21 s warm / 2,376 B per track against the roadmap's 1.32 s / 10,956 B
  (probably cold-vs-warm and different byte accounting). The 15k ceiling rests on
  the larger figure. **Re-measure the rebuild chain end-to-end at 4,000 tracks
  before committing 25 days of worker time to 8,000.**

- **D-89 — fairness is one ORDER BY, and the migration window is NOW,
  2026-08-14.** `claim_next` is strict global FIFO (`ORDER BY requested_at`), so
  under a driver head-of-line blocking becomes unbounded — a 5,000-track playlist
  starves a 20-track import indefinitely. Fix: `origin_kind` / `origin_key` /
  `origin_rank` on `extraction_jobs`, ordering by **`COALESCE(origin_rank, 0)
  ASC, requested_at ASC`**. That single sort is interleaved fair queuing with no
  scheduler, no counters, no locks — round *r* serves rank *r* of every origin,
  so the 20-track import finishes in 20 rounds regardless. `origin_rank` sources
  from `playlist_position`, which `iter_playlist_track_pages` **already computes
  at `fetchers.py:572` and `remember_playlist_tracks` discards**; persist it as
  `PlaylistTrack.position`. **The hazard:** SQLite sorts NULLs FIRST, so ordering
  by a raw `origin_rank` sends every pre-existing queued job to the head of the
  queue — hence `COALESCE`, plus a tripwire seeding NULL legacy rows beside two
  ranked origins. **The queue is empty right now (0 queued, 0 running), so this
  migration is zero-risk today and reorders in-flight work if deferred.**
  Declined for v1: a `priority` lane column — it invites cross-class starvation
  the rank-interleave does not have, and the fix is an aging term nobody will
  tune. One fairness mechanism at a time.

- **D-90 — the MPD's residual value is the PROTOCOL and the FINDINGS, not the
  data; and the literature answers two open questions, 2026-08-14.** Researched
  inline (RecSys Challenge 2018 analysis, arXiv:1810.01520). The challenge's
  evaluation design — ten seed conditions (title-only, +1/5/10/25/100 first
  tracks, +25/100 **random** tracks) scored on R-precision, NDCG and clicks — is
  published and **reproducible on our own corpus, legally, today**; our harness
  currently measures one condition. Top-10 code is on GitHub per the paper's
  Tables 2–3 (code is not data). **Four findings that bear on this repo:**
  (1) **Content features barely helped at scale** — the creative track (external
  data allowed) scored 0.2233 vs the main track's 0.2241, *"marginally worse"*,
  and the winner `vl6` added the full Spotify audio-feature panel for **"no
  substantial and consistent improvement"**. (2) **But KAENEN found the
  condition where audio DOES help** — re-ranking by acoustic centroid distance
  applied ONLY when the seed playlist's audio-feature standard deviation fell
  below a threshold, i.e. audio is a *conditional* signal gated on acoustic
  coherence. That is the same shape as our own measured 7×-on-obscure result, and
  it means the field's null result and our positive one are compatible.
  (3) **The answer to the library-dump question is IDF weighting, not exclusion**
  — KAENEN downweighted tracks appearing in many playlists to alleviate
  co-occurrence popularity bias. Preferred over `MAX_CURATED_PLAYLIST`'s hard
  cut, **but it changes the recorded recall@10 of 0.0534 and breaks
  comparability, so it is the owner's call and is NOT ratified here.**
  (4) **Playlist titles failed** — *"The submitted solutions could not
  effectively use playlist titles"*, and models scored **worse** when the title
  was supplied (overfitting on training-set titles). 113 teams with a million
  playlists could not extract reliable signal from titles, which independently
  corroborates **D-84**. Not replicable at our scale: matrix factorization and
  neural playlist embeddings need the million playlists, not the method.

- **D-91 — the app becomes PER-VIEWER SCOPED with a SHARED, HONESTLY-NAMED
  comparison base (owner, 2026-08-15).** The owner's reframe: *"our app should
  remain separate and be a one-stop shop for a personal exploration of the
  user's own data… trimmed down to only the songs that exist for the user."*
  Two rulings that only work together:
  **(a) The rows you SEE are yours** — every list surface (`/library`,
  `/artists`, `/song` lists, recommendations) filters by the viewer's own
  membership. **(b) The population you are COMPARED against is the whole
  analysed set, named on screen** — *"compared with the N songs this system has
  analysed"*, a claim about the SYSTEM, never about all music.
  **Why both:** (a) alone kills every comparative surface, because a pilot
  user's library is ~39–150 tracks and at that n a percentile is noise, the
  acoustic signature is a z of a mean against its own mean (= 0 by
  construction), `/eras` cannot meet its 20-per-decade floor, and similarity
  ranks a 100-track pool. (b) alone is the status quo the owner objected to.
  Together they fix the actual defect, which was never the statistics — it was
  that corpus-wide claims were rendered in a personal voice with the population
  unnamed. **Consequence recorded:** eight "features" — `energy`,
  `danceability`, `acousticness`, `speechiness`, `brightness`, `punch`,
  `dynamics`, `valence_proxy` — are percentile RANKS against the cached
  population (`perceptual.py:71-88`), recomputed on every mart build, so they
  **move when the corpus grows with no change to the audio**. Under (b) they
  survive, relabelled as ranks. Under a per-user base they would have become
  "loud for you" wearing the same name.

- **D-92 — `corpus_source` is INSUFFICIENT for ownership; a membership fact at
  (user × track) grain is required, 2026-08-15.** S0 as ratified adds
  `corpus_source` to the metadata writers. That is a **first-writer stamp on a
  dimension row** and cannot express two users owning the same song. **Concrete
  failure the day it ships:** a colleague logs in, their `/dashboard` load
  writes "Blinding Lights" first, the row is stamped `pilot`, and **the owner
  loses a song from his own `/library`** — the personal surface silently shrinks
  because someone else logged in first. Cosmetic under the old public-rendering
  goal; a correctness bug in the core surface under D-91.
  **The fix:** a membership fact keyed `(user × spotify_track_id)`, with
  `corpus_source` kept alongside for provenance. **Do NOT split into separate
  physical stores** — two users' copies of the same song must share one
  `{id}.mp3` and one feature row, or every duplicate user costs another 14.7 s
  of extraction and breaks ground rule 6's idempotency guard. One physical
  store, one bridge key, a membership table that fences the population.
  **Tripwire:** `test_ownership_survives_second_writer` — user A writes track T,
  user B writes T, assert BOTH libraries still contain T.
  Live baseline: 1,965 analysed tracks, **1,363 in the owner's playlists, 602 in
  none**, and `track_meta` has **no owner column of any kind**, so "only the
  user's songs" is not currently a computable sentence.

- **D-93 — the architecture is TWO PLANES PLUS A BRIDGE, and the enrichment
  direction in the ruling was backwards, 2026-08-15.** The owner asked to *"add
  our Spotify key to the large dataset of songs."* **That is arithmetically
  impossible** — a `spotify_track_id` only exists on a row fetched from Spotify,
  and Developer Terms §IV.2.a.i separately bars training ML on Spotify Content.
  The buildable mirror image: **a reference table keyed by MBID, and a bridge
  attaching ~60% of OUR tracks to it.** The enriched dataset grows *our* rows.

  | Plane | Grain | PK | Cadence |
  |---|---|---|---|
  | Personal (membership) | (user × spotify_track_id) | composite | on login |
  | Shared song (features) | spotify_track_id | `spotify_track_id` | worker, append-only |
  | **Bridge** | one row per **attempted** track, misses included | `spotify_track_id` | on demand |
  | Reference (AB) | mbid | `mbid` | **NEVER** — frozen 2022-06-23 |

  **Flow rules.** Reference → personal ALLOWED for *labels*, a model trained on
  our features using their labels, and a per-track corroboration class.
  **FORBIDDEN:** AB feature *values* entering `track_features`, the frozen
  77-dim vector, or the 82-col set. Personal → reference **forbidden entirely**;
  the reference table must never gain a `spotify_track_id` column.
  **Enforcement is by construction, not convention:** different PK per plane,
  `data/acousticbrainz/` outside the audit walker's warehouse root, and a new
  audit flag failing if `spotify_track_id` appears under `data/acousticbrainz/`
  or `mbid` appears anywhere under `data/warehouse/` or `data/marts/` other than
  the bridge.

- **D-94 — the reference plane supplies LABELS, never FEATURES (owner,
  2026-08-15).** Two consults independently established the planes are not in
  the same feature space and **no download makes them one**: ours is librosa at
  **22,050 Hz, peak-normalised**, from a YouTube lossy transcode; theirs is
  Essentia at **44,100 Hz, replay-gain-referenced**, from user-submitted
  FLAC/mp3. Everything above 11.025 kHz is *absent* from ours and present in
  theirs — a **bias, not variance**, so it does not average out. MFCCs are not
  comparable across implementations even at equal sample rates (different mel
  filterbanks, log-vs-dB, DCT normalisation); chroma (12 CQT bins) vs HPCP (36
  tuning-corrected bins) are different representations. **Only 3 of 77
  dimensions are honestly comparable** (tempo, key, a dynamics rank) — exactly
  the D-69 restriction, which must not be widened. Research found **no published
  Essentia↔librosa calibration** to borrow, and alignment on the overlap is
  impossible: ~1,170 rows to align a 77-dimensional space is fewer rows than
  parameters.
  **The design that makes the mismatch irrelevant:** take AcousticBrainz
  **high-level** classifier outputs (18 families — voice/instrumental, 4 genre
  taxonomies, 7 moods, timbre, tonal/atonal, danceability, gender, rhythm) as
  *targets* on the ~1,170-track overlap, and train our own model on our own
  77-dim features to predict them. **Train/serve skew disappears by
  construction**, because serving inputs and training inputs are one pipeline.
  Cost: **~1,170 API calls, ~15 minutes, no dump download** — a larger label
  injection than the entire S5 import programme at roughly a tenth of the
  effort, against a constraint measured as label supply.
  **Disk reality:** the low-level JSON dump is **~589 GB compressed against
  768 GB free** — do not attempt. The **~37 GB high-level dump** is the one to
  download, and it must land the same week as R1: AcousticBrainz has been
  answering **3.5 years past its own announced shutdown**. The API is a
  bootstrap; the dump is the asset.

- **D-95 — the reliability bar is GATE-AND-RELABEL, never delete (owner,
  2026-08-15).** Four clauses, all must hold to show a model output to a user:
  (1) **beats the dumbest baseline a user could do themselves**, on the stratum
  the claim is made for, with non-overlapping 95% CIs; (2) **states its
  population and coverage** next to the number; (3) has a **null or shuffle
  control** where the baseline is not obvious; (4) is **stable under re-fit** —
  pre-registered ARI ≥ 0.7 for cluster labels, rank-overlap@10 ≥ 0.5 for
  similarity.
  Applied to today's re-measured numbers (n=1,965):
  **Similarity corpus-wide FAILS clause 1** — recall@10 **0.0557** [0.0494,
  0.0623] against popularity **0.0821**; the harness says so itself
  (`beats_popularity: false`). A general-purpose "similar songs" claim is not
  defensible. **Similarity on the obscure stratum PASSES** — 0.038 vs 0.005,
  **7×**, non-overlapping CIs — so the surface is **re-labelled to name the
  stratum**, not removed. **Clustering passes 1–3**: silhouette **0.1765**, 0 of
  20 column-shuffles reached it. Two corrections to how it is reported:
  **p = 0.0476 is the FLOOR for 20 shuffles**, not a measurement — say "0 of 20
  reached it; p ≤ 0.048"; and **drop z = 461.8**, because the null spread is
  near-degenerate and quoting z invites a reader to hear "462 sigma", which a
  technical reviewer will punish. Honest claim: *"two broad acoustic
  tendencies"*, never *"your two archetypes"*. **Clause 4 is unmeasured for both
  models and is the decisive gap** — if a user's song flips cluster between
  retrains the feature is indefensible whatever the silhouette says.
  **Nothing is deleted.** The eval artifacts — including the two reversals — are
  the strongest portfolio asset in the repo; deleting a model deletes the
  evidence that it was measured.

- **D-96 — the drift bands are reading SAMPLE SIZE, not taste. Measured
  2026-08-15.** `drift_over_rows` → `compute_taste_drift` z-scores within the
  user's own pooled rows and takes the RMS σ-shift between short- and long-term
  centroids. Tracks were drawn from **one population** and the
  `short_term`/`long_term` labels assigned **at random**, so true drift is zero
  by construction; 200 draws per row, real feature data, the shipped function:

  | n_short / n_long | p5 | median | p95 | Band at median (`drift.py:145-149`) |
  |---|---|---|---|---|
  | 5 / 15 | 0.271 | **0.461** | 0.755 | **"Significant drift (active taste evolution)"** |
  | 10 / 30 | 0.169 | **0.348** | 0.567 | "Moderate drift (some exploration)" |
  | 20 / 50 | 0.139 | **0.246** | 0.378 | "Moderate" |
  | 50 / 150 | 0.087 | **0.153** | 0.249 | "Moderate" |
  | 150 / 400 | 0.051 | **0.087** | 0.139 | "Minimal" |

  The null value scales as ≈ `sqrt(1/n_short + 1/n_long)`, so the motion word is
  substantially a function of **how many of the user's tracks have finished
  extracting** — it reads "Significant" early in a session and settles toward
  "Minimal" as the worker drains, with no change in listening. **The score is
  not the problem; the fixed brackets are.** Replace them with a per-user
  permutation null: permute that user's own labels, and report where the
  observed score falls in the null at *their* n. **What falls with the bands:**
  the archetype's motion axis, the 12-cell taxonomy grid, the `/classify`
  narrative, and part of the RAG grounding — one test invalidating a chain of
  four surfaces.
  **Two adjacent defects found in the same pass.** (1) `analytics.html:27-60`
  advertises 12 archetypes but the live model is **k=2**, where `Eclectic`
  requires ≥3 occupied clusters (`archetype.py:58-66`) — **four names no visitor
  can ever be.** The taxonomy was built not to drift from the *thresholds*; it
  drifts from the *model*. (2) `drift.py:127` prints an emoji that raises
  `UnicodeEncodeError` under Windows cp1252, and `drift_over_rows` wraps the
  call in a bare `except` returning `None` — so on a console-encoded stdout
  drift **silently disappears rather than erroring**.

- **D-97 — the AB overlap is a HIDDEN ERA FILTER, and it is the likeliest way a
  label model quietly lies, 2026-08-15.** Measured end-to-end on 300 random
  corpus ISRCs (seed 20260814): ISRC → MusicBrainz **87.3%**, MBID →
  AcousticBrainz **68.7%**, **end-to-end 60.0%** — inside the pre-registered
  50–62% band, which was registered before the join was ever run. But the
  covered set is **100% pre-2022-06-23**: **0 of 65 post-dump tracks matched**,
  while **22.7% of the corpus is post-dump**. A model that has never seen a
  2023–2026 release, scoring a corpus full of them, is train/serve skew by
  release era. **Tripwire:** R2's metric artifact must contain a pre-dump AND a
  post-dump number or the test fails — making the omission impossible rather
  than merely observable.
  **Spec corrections recorded** (`PHASE5_AB_SPEC.md`): ISRC supply is **99.8%
  of analysed (1,961/1,965)**, not the 5.6% the spec still states — J0.5 is
  unblocked today; `MB_MIN_INTERVAL_S=1.1` **503s in practice** (measured at
  1.15 s with a compliant UA) and needs ≥2.0 s plus exponential backoff;
  submissions per MBID are **median 40, mean 84.1, max 594** on our repertoire,
  not the "~3.9, capped ~10" assumed — which makes the cross-submission
  agreement filter far stronger than planned. Two pre-registered predictions
  already read backwards at n=77 and are recorded before any re-tuning: octave
  bias predicted `WE_DOUBLE ≥ 3× WE_HALF`, measured **0 vs 2**; PARALLEL
  predicted 18–28% as the leading key weakness, measured **5.2%** while FIFTH is
  **26%**.
  **D-72 amendment:** the ±3 s duration filter resolves only 9 of 38
  multi-candidate cases, but **26 of the 38 have all candidates within 3 s of
  each other** — MusicBrainz duplicate entities for one performance. As written,
  D-72 discards **~9% of the corpus** for no reason. Add a branch: candidates
  mutually within tolerance and carrying no reproduction marker ⇒
  `mb_match_type='duplicate_entity'`, pick deterministically (lowest MBID),
  record `mb_candidates_n`. Marker-reject still runs first, so precision holds.

- **D-98 — MBID is a FOREIGN ATTRIBUTE on the bridge, never an identity for our
  tracks; ground rule 1 is intact, 2026-08-15.** The rule bans a second identity
  *for our tracks* — a second key our own tables join on. MBID is the PK of a
  foreign table appearing as a foreign-key attribute on exactly one of ours.
  **Three conditions, enforced not assumed:** (1) exactly one table maps the
  two — the bridge, PK `spotify_track_id`; (2) no table under `data/warehouse/`
  or `data/marts/` other than the bridge carries an `mbid` column; (3) `mbid` is
  **never declared UNIQUE** and never joins two of our tables to each other — it
  is legitimately many-to-many in both directions (**144 ISRCs map to >1 track**
  on our side; **14.5% of ISRCs return multiple recordings** on theirs).
  **The violation to guard against:** someone adds `mbid` to `dim_tracks` "for
  convenience", a later query joins through it, and 14.5% of rows **fan out,
  silently inflating every artist-level aggregate.** Condition 2 is a tripwire,
  not a style rule: `test_mbid_never_leaves_the_bridge` walks every parquet
  under `data/warehouse/` and `data/marts/` and fails on any `mbid` column
  outside the bridge. Also required: the bridge holds **one row per ATTEMPTED
  track, misses included**, with a closed `miss_reason` enum — a dropped miss
  row corrupts the coverage denominator, and coverage is the gating figure for
  the entire reference plane.

## Sequence — Vision D (owner-approved interleave, D-29)

- **Phase 1 — bugs + quick wins** (fast, mostly frontend, high-value):
  **D-31 rename** (drop "Taste Pilot" → "Vercillo Analytics", trivial) ·
  **B1** (seed bug) · **H3** (popularity hover) · **H4** (UI cut-off sweep) ·
  **N1** (stats explainer) · **N2** (archetype taxonomy) · **O1** (dedup) ·
  **H0 + H7 guest demo persona** (D-30 — the interview showpiece: guest
  rendering core + owner-data snapshot + "View as guest" button; pulled forward
  from Epic H because its interview value is highest-leverage now).
- **Phase 2 — MPD + Spark** (data-platform depth): **J0 → J1 → J2 → J3** +
  **O2** (match hardening folds in as the corpus grows).
- **Phase 3 — share + publish** (last): **H0/H1/H2/H5/H6** (full public
  showcase) · **Epic I** (playlists — pairs here, needs re-consent) ·
  **Epic K** (agentic chat/bucketing — benefits from the richer post-MPD data) ·
  **L-lite → L-flip** (case study, then public GitHub).

Same ground rules throughout: bridge key, Parquet, PKCE-no-secret, REAL data
only (synthetic = test fixtures for code-correctness only), $0, evals before LLM
surfaces, live browser validation to close every build.

---

# Vision E — the product era (Phases 3–6, specced 2026-07-14)

**Context:** Vision D Phase 1 is 8/8 COMPLETE. The owner re-scoped the arc in an
orchestrated design session (consults: `webapp-expert` IA plan + the
`research-expert`'s first outing → [`docs/SPOTIFY_API_RESEARCH.md`](SPOTIFY_API_RESEARCH.md);
four owner forks answered). **The mission, in the owner's words:** this website
is step one toward a **robust, free, legally-obtained audio-feature dataset
replacing the deprecated Spotify API**, enabling more complicated ML later. The
research confirmed that framing is not a stopgap — extended quota now needs a
≥250k-MAU registered business, so **local derivation is the permanent
architecture**.

**Load-bearing research finds (full brief in SPOTIFY_API_RESEARCH.md):** there
were TWO deprecation waves (Nov-2024 + Feb-2026); `GET /artists/{id}/top-tracks`
is removed with **"no replacement"**; batch gets + popularity + genres are
removed-on-paper but **still answering on our PKCE tokens** (enforcement appears
token-type-staged — borrowed time, absent-safe, never load-bearing); playlists
are **own+collaborative only**; the **5-seat cap is the platform ceiling**;
search is limited to 10; playlist items page at 50; the guardrails file needs a
second correction wave.

## Decisions (owner, 2026-07-14)

- **D-32 — roadmap re-sequenced (supersedes D-29's phase order):** Phase 3 =
  the full product surface + publication exit-gate (H remainder + I + NEW Epic P
  artists/genres + O2 + L). Phase 4 = Epic K formal (agentic chat). Phase 5 =
  MPD (Epic J shape unchanged; Spark un-parks here). Phase 6 = the ML capstone.
- **D-33 — artist top-10 doctrine:** the artist page's core is DERIVED — "**your**
  top tracks by this artist" (ranges/ranks we already store, 0 API calls,
  always renders). The live official top-10 is attempted **absent-safe, authed
  only, never load-bearing** (deprecated, no replacement; verify live at build
  per journal #20) with an honest caption when dark. Acquisition for any
  rendered artist-track list = the **analyze-on-demand button** (explicit,
  bounded — the Epic-I pattern).
- **D-34 — top-tracks fetch depth 20→50 per range** (the "why only 39 songs"
  root cause: 3×20 with overlap ≈ 39 unique). Extract a `_TOP_LIMIT` constant
  so the My-Library "why N" explainer derives from it and can't lie. New-user
  first analysis grows to ~1.5–2.5 h worst case — absorbed by the durable queue
  + O1 dedup guard; the owner's own corpus grows on his next login.
- **D-35 — nav IA (webapp-expert):** six items, two visually-grouped clusters —
  **You:** Dashboard · Analytics · Artists / **Corpus:** Library · Explore ·
  Recommend. Library holds the ONLY tabs (All songs · My songs · Playlists —
  "My Library" is a tab, not a 7th item). Genres live INSIDE Artists (the only
  place the data honestly exists). Deep-dives (`/song/{id}`, `/artist/{id}`)
  stay out of nav. **Guest lands on /dashboard** (read-only replica).
- **D-36 — artist metadata serving path:** a new **`artist_meta` cache table**
  (artist_id PK, name, genres, followers, popularity, image_url), populated
  FREE at dashboard build (we already fetch genres+images every login and drop
  them); `dim_artists` is a one-time seed, not a serving path. `artist.genres`
  is now docs-Deprecated → the stored copy is the system of record; every genre
  surface carries the coverage-honesty caption (journal #9).
- **D-37 — playlists (Epic I, research-corrected):** own + collaborative
  playlists ONLY (platform reality — design the picker around "your playlists",
  no arbitrary-URL box). Scopes += `playlist-read-private
  playlist-read-collaborative` → **all 5 seats re-consent**. Items page at 50
  (`min(limit,100)` must become 50); read `item`/`items.total` with deprecated
  fallbacks; `snapshot_id` skips unchanged playlists; explicit per-playlist
  Analyze button + config caps (default 10 playlists / 500 tracks per user);
  429 → sleep(Retry-After) in the ingest loop.
- **D-38 — the public-GitHub flip is the Phase-3 EXIT GATE** (case-study/README
  written mid-phase; flip lands after artists/library/playlists are live, so
  the repo goes public showing the full dashboard).
- **D-39 — Phase-4 scope:** K0 = an interview-style design session
  (llm-rag-expert + the KB) producing K's own phased plan. **Committed builds:**
  agentic RAG chat (gemma4, tool-use over the P5 read-only DuckDB core) +
  **multimodal upload** (user uploads their OWN audio → full DSP → their
  library — legally clean, directly serves the dataset mission). **Gated
  explorations (design-docs with explicit data-requirement go-gates):** LoRA
  adapters + RL-updated recommendations — with ≤5 users there is today no
  adapter-training corpus and no RL reward signal; the go-gate names the data
  that would unlock each.
- **D-40 — the D-18 public flip lands in TWO slices (owner via lead, 2026-07-15,
  P3.3):** the corpus context builders (`_explore_context`, `_recommend_context`)
  hard-require a user taste (`return None` without `range_ids`), so a blanket
  anon gate-drop is a real builder refactor, not a cheap flip. Split:
  **(a) shipped in P3.3** — `/library` (new, population-only by design) + `/song`
  + `/spectrogram` go public now (all three are taste-free), which already
  delivers the core D-18 value: anyone browses the catalog and opens any song's
  deep-dive with no login. **(b) deferred** — `/explore` + `/recommend` stay
  viewer-gated until a dedicated slice makes their builders render population-only
  (visitor overlay absent) + their templates handle the no-taste state. That
  slice is the true "corpus fully public" step; it precedes or accompanies the
  P3.7 exit-gate flip.

- **D-41 — playlist import caps + membership (owner, 2026-07-15, P3.4):**
  per-import cap = **100 tracks** (`config.PLAYLIST_IMPORT_CAP`, env-tunable) —
  a TOTAL, enforced by slicing `ids[:cap]` before enqueue (the fetcher `limit`
  is only a page size, so passing it doesn't bound the fetch). Analyze is
  restricted to the user's **own + collaborative** playlists (membership checked
  server-side BEFORE any fetch) — the song cache is public corpus data (D-18),
  so this bounds who can inject tracks into it + burn worker time; the cap is
  the load-bearing throughput control either way. Adding the two playlist scopes
  forces **all pilot users to re-consent** on next login (proactive
  `has_playlist_scope` check → a graceful re-consent CTA on `/playlists`, not a
  403); the scope list + privacy copy derive from one `config.SCOPES` source.

## Phase 3 — the product surface (build order)

- **P3.0 — groundwork (fetcher hardening + the 50 bump):** `_TOP_LIMIT=50` +
  explainer plumbing (D-34) · playlist fetcher fixes (50/page, `items` fallbacks,
  spotipy URL check) · search limit 10 · batch-`/artists` singles fallback
  (≥0.5 s throttle) · **guardrails-file refresh wave 2** (per the research
  brief's flagged conflicts) · capture artist `popularity` in
  `fetch_top_artists` (absent-safe).
- **P3.1 — artist_meta foundation (D-36):** table + `remember_artists()`
  (preserve-if-absent) + `all_artist_meta()` · `track_meta` += `album_image_url`
  + `primary_artist_id` (both already on fetched rows, currently dropped) ·
  one-time `seed_artist_meta.py` from `dim_artists` · dashboard build persists
  what it already fetches.
- **P3.2 — Epic P: Artists.** `/artists` (viewer): your top artists, hover card
  (overall popularity · genres · aggregate audio features across OUR analyzed
  tracks, grouped by primary artist) + ONE form-GET comparison chart (ranked
  bars per picked perceptual feature) + genre chips/filter + genre comparison
  (D-35: genres live here). `/artist/{id}` (viewer): your top-5 by this artist
  (derived core) vs the official top-10 (absent-safe live, authed, D-33) +
  **"similar in your library"** (artist_profiles acoustic centroids — the
  honest related-artists replacement: "sounds alike HERE", labelled so) +
  analyze-on-demand POST (authed, ≤10 tracks).
- **P3.3 — Epic H remainder: Library. ✅ SHIPPED (2026-07-15, 06da10d).**
  `/library` public (D-18): the H1 catalog over the full cache —
  search/sort/filter (form-GET), `duplicate_of` "same recording as" annotation,
  album art · tabs **My songs** (viewer: your analyzed ∩ catalog + the honest
  "why only N" explainer derived from `_TOP_LIMIT`) and **Playlists** (authed
  placeholder; P3.4). `/song` + `/spectrogram` flipped public alongside it.
  Per **D-40** the corpus flip is partial: `/explore` + `/recommend` stay
  viewer-gated pending a taste-optional builder refactor (deferred slice).
- **P3.4 — Epic I: playlists (D-37/D-41). ✅ SHIPPED (2026-07-15, commits
  30cb7b9/cccad88, 401 tests, deployed ALL-FALSE; authed live-path pending
  owner re-login).** Re-consent landed FIRST (P3.4a: playlist scopes +
  `has_playlist_scope` + privacy disclosure, single-sourced). `/playlists`
  (authed): re-consent CTA vs own+collaborative card list. `POST
  /playlists/{id}/analyze`: scope+membership gated → server-side re-fetch →
  cap-as-total slice → remember_meta → enqueue (O1 guard); coverage reported via
  a session flash (not a query param — XSS-safe). **Deferred (own slice):**
  per-playlist coverage on the LIST ("12/40") needs a playlist→ids membership
  table (not cache-cheap today) — shown at Analyze time instead; and `/status`
  playlist attribution (must NOT reuse `range_ids`, which drives taste analytics).
- **P3.5 — guest dashboard replica (owner ask). ✅ SHIPPED (2026-07-16,
  commit 3158f49, 409 tests, deployed ALL-FALSE, guest path browser-validated
  live on real data — 117/117 coverage, drift 0.141σ, artist genres joined).**
  Built as specced EXCEPT one deliberate deviation (journal #27,
  derive-don't-transcribe): the snapshot schema is UNCHANGED — display data is
  derived at render (`library_rows` for name/art/popularity, `all_artist_meta`
  for genres/images, features for ✓/hover), so no re-snapshot ordering
  dependency exists and the snapshot can never go stale against the cache.
  `guest_dashboard_context()` (zero API calls — tests rig fetchers to explode) ·
  `/dashboard` branches authed→live / guest→replica / else→/ · `/guest` lands
  on /dashboard · ask-form authed-gated · nav shows Dashboard to guests.
- **P3.6 — H5 + H6 + O2. ✅ SHIPPED (2026-07-16, commits 0562601/486384f/
  22f87e9, 417 tests, deployed ALL-FALSE; H5 Worker deploy = owner's 2-min
  dashboard step, doc'd in SELF_HOSTING §6a).** O2: `resolve_youtube_match`
  scores ytsearch5 candidates by title keywords + duration-vs-`duration_ms`
  bands (pure, offline-tested), logs every decision, records
  `match_confidence` per extraction (`_ADDED_COLUMNS` FLOAT, preserved on
  rewrites). **Heuristic-v1 weights are selection+recording ONLY — no hard
  rejection; the rejection threshold awaits corpus evidence (owner/Fable
  signs).** H6: the landing explains the three access tiers (browse freely /
  demo / login, demo tier honestly disappears without a snapshot). H5:
  `infra/cloudflare/origin-fallback-worker.js` — origin-down family
  (502/504/521-523/530) → an honest 503 "runs on-demand" card; healthy origin
  passes through untouched; /healthz + non-GET keep machine-readable truth.
- **P3.7 — Epic L lite → flip (D-38, the exit gate). ✅ READY TO FLIP
  (2026-07-16, Fable session 39): every item done except the flip itself —
  the owner's hand.** Dead-file sweep (PR_REFERENCE→legacy, role
  prompt→.agent_prompts) · `docs/CASE_STUDY.md` · README product-era pass +
  run-it-yourself · MIT LICENSE · gitleaks 8.24.3 over ALL history (3 findings
  = the one rotated-dead secret) · agile-coach pre-flip review (caught 3
  blockers: employer email in commit metadata → mailmapped to live.com; a 2nd
  pilot name → genericized; missing KB .gitignore → added) · `git filter-repo`
  ×2 (replace-text: dead secret + both pilot names · mailmap · KB removed from
  all history D-21 · ALL `__pycache__`/.pyc stripped — the secret survived
  inside committed BYTECODE from the original upload; caught by the
  post-rewrite verification sweep, journal #32) · force-pushed · re-verified
  clean (gitleaks "no leaks found"; full-value/name/email/KB/pyc greps all
  zero) · 417 tests green · CI green on the rewritten history (after fixing a
  test-only cookie-jar ordering flake) · app-verify ALL-FALSE. **Remaining:
  GitHub Settings → Danger Zone → Change visibility → Public (owner). Phase 3
  EXITS when the flip lands.**

**Phase-3 accept:** all six nav surfaces live + browser-validated at
375/768/1280 (anon, guest, authed × the gate matrix); playlist ingest proven on
a real playlist end-to-end; guest dashboard renders the replica with art; the
repo is PUBLIC with the case study. Tests green (CI-equiv) + both audits at
every slice; every genre/borrowed-time surface carries its honesty caption.

## Phase 4 — Epic K formal: "Talk to your data" (the owner's reset, 2026-07-17)

**✅ K0 DESIGN SESSION DONE (2026-07-16, session 41) → ✅ RESET + DEEPENED
(2026-07-17, session 42, Fable + data-platform + the NEW chat-analyst-expert;
decisions D-42…D-50).** The owner's product frame: **an on-demand data
analyst for your music** — it develops a grounded STORY from your analyzed
songs and answers AD-HOC questions; **gemma4:12b local ONLY** (the
deterministic fallback stays the D-5 safety net; gates decide SCOPE, never
provider); **every prompt+response logged** into a review-session flywheel
(the logs are the dataset that eventually un-gates K5); **RTCROS** is the
prompt contract; and a **data-first SEMANTIC LAYER** precedes any chat.
K0's original exit items stand (the `force_fallback` fix; the first dated
gemma4 baseline — softer than committed: 2 of its classify "LLM" grades were
actually fallback output after cold-load timeouts; re-baseline with per-case
sources before any D-48 delta claim).

**The load-bearing probe finding (2026-07-17, data-platform, VERIFIED-live):
the corpus is now 796 analyzed tracks** (6.8× since the public flip — real
playlist imports) **and the planes have diverged**: the star-schema gold that
`warehouse_agent` reads is frozen at Jul-4 (118 tracks) while cache+marts are
live at 796. Un-fixed, the chat contradicts itself ("796 analyzed" in the
story, "118" from ad-hoc SQL). Also: clusters cover only 39% (trained Jul-11
on 311), and 2 broken extractions (tempo 0 / −180 dBFS) would poison
superlatives. **Hence K0.5 below — the data floor ships before any chat.**

- **D-42 — the eval-first spine + gate thresholds (owner):** every K slice
  builds its golden set BEFORE its feature (journal #25). **SAFETY checks
  gate at 100%** (`no_invention`, the injection set, `canonical_name_preserved`
  — one failure = no ship, never averaged away); **QUALITY checks gate at 80%**
  (`must_cite`, `context_carry`, tool selection). Each new set is versioned
  (`_v1`), grown-not-overwritten, graded deterministically, and reported
  disaggregated beside the constant baseline AND the deterministic fallback
  (the honesty anchors: fallback 15/15, constant 0/15 on the existing set).
- **D-43 — K1 `/chat` access (owner): viewer-gated + capped.** Authed + guest
  sessions only (the /explore gate), ~20 turns/session, server-side history
  `{taste_snapshot frozen at session start, turns[]}`. Ctx budget (8192):
  system+contract ~350 · grounding ~2K recomputed once per session · rolling
  history ~4K, drop-oldest verbatim (NO summarization — a second LLM call
  that can hallucinate) · output 1024. Marts stay OUT of K1 (the pre-composed
  taste object is the higher-precision path); marts enter only via K2 tools.
  Per-turn fallback exactly as today: a degraded turn answers from the pinned
  taste object (D-5), stateless by design. **Build order: the cheap probe
  FIRST** — script the chat golden cases as raw calls against live gemma4 and
  read ~20 turns before building any session machinery; if 12B can't carry
  4 turns, **cap at 2-3 (RESET 2026-07-17: gemma4-only — no hosted routing;
  gates decide scope, never provider).** Chat has TWO modes over one budget:
  **STORY** (develop the listener's data story — ≤3 sections, its own golden
  cases before the feature) and **ADHOC** (answer the question from context).
- **D-44 — K2 tool-use SHIPS, gated (owner — the expert recommended deferring;
  owner chose ship):** gates = K1's GO passed AND the injection set at 100%.
  The expert's "per-user warehouse isolation" blocker DISSOLVES under D-18 —
  the gold warehouse is the owner's own deliberately-public corpus (the same
  data /library serves anonymously); session taste never enters the sandbox.
  Design: gemma4 has NO native tool API → JSON-action loop in the existing
  `format=json` envelope (`{thoughts, action:{tool,args}} | {thoughts, answer,
  cited}`), reusing `_parse_llm_json`; **depth cap 3** (schema → query →
  answer; on cap-exceed degrade to the K1 grounded fallback); tools = the P5
  trio as-is behind `is_safe_sql` + the locked sandbox (D-10), except a
  **chat-specific max_rows≈20** re-injected as a compact rendered table (the
  MCP path keeps 200). The injection eval set covers three attack classes:
  prompt-injection via track/artist names in the grounding (untrusted library
  strings — the case exists TODAY at `_grounding_text`), SQL injection via
  chat (proves `is_safe_sql` + readable rejection), and tool-arg manipulation
  (max_rows clamp, file-function `_FORBIDDEN`, sandbox backstop) — plus a
  guard-bypassed control run to prove the eval distinguishes guarded from
  unguarded. **RESET 2026-07-17: the hosted escape hatch is DEAD (gemma4-only,
  owner) — if gemma4 can't clear the tool bar, K2's gate stays closed and chat
  ships story+adhoc-grounded only; the flywheel + future adapters are the
  improvement path. The ad-hoc engine reads the D-49 SEMANTIC MARTS, never
  the frozen star schema (the plane-divergence fix). The hosted code arm stays
  DORMANT (provider-agnostic infra, no key in prod), config default flips to
  `ollama:gemma4:12b` at K1 ship.**
- **K3 — LLM bucketing/labeling (additive only, D-5):** deterministic cluster
  names stay canonical; the LLM writes optional grounded descriptions.
  Graders: `canonical_name_preserved` 100% (a single rename = D-5 violation),
  `grounded_in_centroid` (must cite the top-|z| dims that produced the name),
  `no_invention`, vs the name-only baseline. Independent of K2.
- **D-45 — K4 multimodal upload (owner). STATUS: RE-HOMED to Phase LLM-2
  (D-55, 2026-07-22) — design unchanged, deferred not descoped.** caps **20 MB · 10 min · 10 uploads/
  user** (config-tunable); bridge key = **`up` + 20 hex of the content hash**
  (base62-charset-safe → every existing regex guard + `{id}.mp3` filename
  path works unchanged; collision-proof vs 22-char Spotify ids; identical
  uploads dedupe for free — ground rule 1 satisfied, no second id system).
  Validation gateway in front of the EXISTING worker path (DSP 100% reuse):
  content-sniffed allowlist (mp3/wav/flac/m4a — magic bytes/ffprobe, never
  extension), byte cap before decode, ffprobe duration before decode,
  hardened ffmpeg (`-nostdin`, `-t <cap>`, `-vn`, single audio stream,
  subprocess timeout, temp-dir output). A NEW non-LLM attack surface: gets
  its own security review, not an eval score. The legally-cleanest
  acquisition path we have.
- **D-46 — K5/K6 stay design docs with countable go-gates (owner):** K5 LoRA
  personalization requires a PROVEN prompt plateau on a named golden dimension
  + ≥200-500 human-verified examples matching deployment marginals — a 5-seat
  pilot cannot produce either; gate = "materially more users" (Epic M's
  trigger). K6 RL-tuned recommendations require thousands of explicit
  thumb events via K1's chat (5 users produce dozens); **Spotify-fetched
  fields are NEVER reward inputs** (ground rule 3). Neither is built in
  Epic K. **The D-47 review flywheel is the official COUNTER toward K5's
  200-500 (visible in every review report) — the counter is not the gate.**
- **D-47 — chat logging + the review-session flywheel (owner, 2026-07-17:
  log ALL + /privacy disclosure + 90-day retention; graded rows kept).**
  Two serving-DB tables (house style, soft refs, no auth sid — a fresh
  `chat_session_id` uuid4): **ChatLog** designed for the REVIEW READER
  (mode, prompt_version, user_question, the FULL rendered_context sent,
  raw_model_output, parsed_answer, cited_entities, source llm|fallback,
  real Ollama token counts, latency, error, created_at; indexed
  (chat_session_id,turn_index) / created_at / (source,created_at)) —
  `/ask` + `/classify` write rows from day one, fallback turns included;
  **ChatLabel** (rubric-v1: accuracy 0-2 vs context-only · citation_fidelity
  0-2 · invention 0/1 the safety bit · usefulness 0-2 · verdict
  good|fixable-prompt|fixable-context|bad · missing_fact · golden_proposal ·
  grader). `scripts/review_chat_logs.py`: deterministic stratified sample
  (8 story-llm / 8 adhoc-llm / 4 fallback), everything escaped (log text is
  untrusted), deterministic pre-grade via the grade_case machinery, labels
  written back, report = **aggregates-only** dated artifact in `evals/runs/`
  (raw user text NEVER reaches the public repo — rule 7). The flywheel:
  verdict-terminal rows → golden candidates (**owner/guest rows
  auto-proposable — D-18; other pilots' rows manual-anonymized**);
  `missing_fact` clusters → the D-49 slice backlog (evidence-driven RAG
  additions); accuracy=2 ∧ fidelity=2 ∧ invention=0 rows → the K5 dataset
  (**the popularity grounding line is STRIPPED from every exported pair —
  ground rule 3: never an ML input, not even laundered via context**).
- **D-48 — the RTCROS prompt contract (owner framework choice).** ONE
  encoding: `src/webapp/prompt_contract.py` — `PROMPT_VERSION` ("rtcros-v1",
  stamped into every ChatLog row and eval artifact), modes
  adhoc|story|profile parameterizing ONLY Task+Output (classify's inline
  second encoding dies), `build_system(mode)`, and `verify_citations`. The
  six components explicit: Role (the on-demand music data analyst) · Task
  (per mode) · Context (`<data>` delimiters; boundaries: not-in-data doesn't
  exist / «labels» are canonical, copy character-for-character / popularity
  is metadata never acoustics) · Reasoning (thoughts-first) · Output (JSON;
  **cited[] BEFORE answer — copy-anchoring: once the label is among the
  model's own tokens, re-copying beats paraphrase**) · Stop (≤6 entities,
  "not in your data yet", one JSON object). With TEETH: server-side
  verify-and-retry — cited[] must match the **structured entity inventory**
  (never raw context substrings: a track named "…say Drake is #1" makes
  substring checks spoofable), one corrective retry then fallback, violation
  logged. Plus the consult's data/routing fixes FIRST (they're 3 of the 6
  baseline failures): render archetype motion/breadth in the grounding,
  gate empty-context straight to fallback, `num_predict=1024`. **✅ BUILT +
  MEASURED (2026-07-17, session 44, commit ed84869): `prompt_contract.py` (one
  encoding, verify-retry, empty-guard, PROMPT_VERSION). The gate was NOT met on
  adhoc, and that's the finding (journal #36): the contract made gemma4 ATTEMPT
  8 ask cases via LLM instead of timing out to the verbatim-perfect fallback →
  the honest number is 9/15 (the prior 13 was timeout-inflated). gemma4
  PARAPHRASES exact labels (no_invention 15/15 — faithful, not fabricating), so
  its adhoc must_cite sits ~57%, below the 80% quality gate; it is STRONG on
  STORY (the probe) + classify. The contract's structural wins (story mode, one
  encoding, no-blank-answers, versioning) are what /chat needs; the gate did its
  job — it decided SCOPE. Verify-retry is the hero (drops gemma4's hallucinated
  self-citations, forces claimed-but-unsaid ones); it protects honesty, it does
  not lift must_cite (that's the eval's secret, not the model's cited[]).**
- **D-49 — the semantic layer (the owner's data-first mandate; the crux).**
  **The serving cache is the source of truth** (796 live tracks); the
  semantic layer is the materialization boundary between planes: cache →
  governed Parquet marts (post-drain hook, atomic replace, idempotent) →
  BOTH the story composer and the ad-hoc DuckDB engine read the SAME fresh
  files. Views: **corpus_facts** (per-feature stats — always preloaded),
  **track_card** (per bridge key: perceptual + meta + cluster label +
  percentile ranks + **feature_valid** — the no-broken-superlative gate),
  **artist_rollup** (keyed by `primary_artist_id`, NEVER name),
  **cluster_profile** (stamped `trained_at` + `coverage_pct` — honest about
  the 39% lag), **feature_dictionary** (unifies feature_catalog +
  column_descriptions: layer/tier/unit/**direction**/percentile_source/
  **caveat** — rule 3 becomes a row the model is handed, not tribal
  knowledge). Per-viewer views (viewer_story, range_delta) stay serving-
  plane, computed on read, never persisted. **Retrieval: NO embeddings** —
  every question here is SQL-addressable by a stable key; a vector search
  can miss the true max (bad retrieval is negative information); FAISS
  already owns acoustic similarity. Chunk taxonomy = entity CARDS
  (corpus-stats ~350 tok + cluster ~100 + top-15 artists ~600 + viewer
  story ~200 preloaded ≈1.4K, inside the 2K pin; track cards on-demand via
  SQL or entity mention). The frozen star schema remains the batch/portfolio
  showcase — **the chat never reads it**. Tripwires ship WITH the layer:
  plane-coherence (ad-hoc count == mart count == cache count — FAILS today,
  by design), no-broken-superlative, dictionary parity, key resolvability.
  A card carries `population_n`; percentile phrasings are never cached
  across rebuilds.
- **D-50 — the chat-analyst-expert agent (owner ask, created 2026-07-17):**
  `.claude/agents/chat-analyst-expert.md` owns the Talk-to-your-data surface
  (semantic-layer consumption, RTCROS, chunk/retrieval, the log→review
  flywheel); data-platform keeps the mart builds; llm-rag keeps the eval
  harness + provider mechanics. First outing delivered the D-47/D-48 drafts
  + the baseline autopsy (3 prompt / 2 context / 1 routing failure).

**Build order + routing (resequenced 2026-07-17 — data first):**
- **K0.5 — the data floor (FIRST; Opus w/ Fable sign-off on the data
  actions):** re-baseline w/ per-case sources (llm-rag lane) · the 2
  grounding fixes + empty-context gate + num_predict · the semantic marts +
  feature_dictionary + post-drain wiring + the 4 tripwires · repoint the
  ad-hoc engine at the semantic marts · resolve the 2 broken extractions
  (re-extract or dead-letter — owner ratifies) · decide online cluster
  assignment in the post-drain hook (recommended) or stamp the lag honest.
- **K1 — ✅ COMPLETE (probe + contract 2026-07-17; story-led /chat + D-47
  ChatLog 2026-07-18, commits fbf0c81/7c649f2). Next: K1.5 the review flywheel
  (`review_chat_logs.py` + first review session).** The probe
  (af7ba68) + the RTCROS contract (ed84869) are done. **Owner decision
  (2026-07-17): /chat is STORY-LED** — it opens with gemma4's generated data
  story (its proven strength); adhoc questions work too, with the deterministic
  fallback carrying label-heavy ones (gemma4's adhoc must_cite is below gate);
  every turn logged (D-47) → the flywheel + K5 adapters lift adhoc. Remaining:
  `golden_chat_v1` (story + adhoc + context_carry) → the viewer-gated /chat w/
  ChatLog from turn one.
- **K1.5 — ✅ TOOLING SHIPPED (2026-07-18, commit 365d929): review_chat_logs.py
  + chat_review.py + ChatLabel, ran live on the 23 real logs.** The first
  HUMAN review session (owner: `--sample` → grade → `--commit` → `--report`) is
  the remaining step → graded rows, golden promotions, the K5 counter starts.
- **K2 injection evals (FABLE) → K2 loop (Opus, gated)** → **K3 (Opus)** →
  K4 gateway (RE-HOMED to Phase LLM-2, D-55) → **K5/K6 docs
  (Fable, when gates trip).**
- **PHASE 4 CLOSEOUT (2026-07-22): Epic K's CHAT SCOPE — K0–K3 — is SHIPPED**
  (story-led /chat + the injection-gated SQL tool loop + grounded cluster
  prose, all evals-guarded, live, guest-validated). **K4 is RE-HOMED, not
  delivered** (D-55); K5/K6 remain D-46 gated design docs. Honest wording
  everywhere: say "Epic K's chat scope is complete" — never "Epic K complete."
- **D-55 — the K4/K5/K6 re-sequence (owner, 2026-07-22).** K4 moves to a new
  **Phase LLM-2** (after Phase 5 MPD, before Phase 6) under an **APPETITE
  gate** — "owner appetite / prototype proven." It is buildable today and may
  jump forward at any time (e.g. as an interview showpiece); it gains nothing
  from MPD, and nothing in Q/R/MPD depends on it (verified both directions).
  **K5/K6 keep D-46's DATA gate** (200–500 graded examples / thousands of
  thumb events — "materially more users") and their eventual BUILDS land in
  **Phase 6** (single home — Phase LLM-2 is K4's home only). Rationale:
  working prototype first (Phase 4.5 Q/R), then the data-platform meat
  (Phase 5); upload demand is unproven at 5 seats and K4 is a new non-LLM
  attack surface (its Fable-security-review + Opus-plumbing routing survives
  the move). **Split-note correction folded in:** gemma4:e4b's place in the
  K2d model split is earned TODAY as the story/classify/cluster voice (5/5
  golden classify; the K3 blurbs); its audio-input capability is a HELD
  OPTION, not the split's justification — D-45 as written is DSP-over-uploads
  and never feeds audio to e4b (an "LLM listens to the audio" K4 would be a
  scope expansion needing its own decision + a VRAM re-check against the
  9.5/12 GB co-residence budget). **Ratified the same day:** provenance-QA
  (Q4's review sessions) is EXEMPT from the QA-until-testers deferral —
  corpus data-quality, not tester-scoped; and Q3's feature-shift →
  cluster-identity/archetype change is an ACCEPTED consequence (precedented:
  the session-50 retrain).

## Phase 4.5 — provenance QA + the artist knowledge base (owner's "phase 2", specced 2026-07-17)

**Entry criterion (amended by D-55, 2026-07-22): Epic K's chat scope (K0–K3)
shipped; K4 re-homed — SATISFIED 2026-07-22, Phase 4.5 is OPEN.** Two epics
from the owner's QA note (session 42, screenshots in hand): acquisition
transparency ("provide the YouTube source so we can validate it's the actual
song") and Artists 2.0 ("the artist tab overall 2.0"). Decisions D-51…D-54.

### Epic Q — acquisition provenance & QA

- **D-51 — the provenance schema, captured AT extraction (owner: "extract and
  store all relevant metadata … consistency and standards").** New table
  **`track_provenance`** — one row per EXTRACTION EVENT (append-only history;
  current = latest per bridge key): `spotify_track_id` · youtube_url ·
  youtube_video_id · youtube_title · channel/uploader · youtube_duration_s ·
  upload_date · the search query used · match score/confidence/
  duration_delta_s · matcher version (heuristic-v1…) · candidate_count ·
  audio format/bitrate · dsp_version · extracted_at. Everything yt-dlp's
  match already knows, persisted instead of discarded. Exported post-drain as
  a **Parquet provenance mart** (the analytic table the QA review reads).
  **Exposure:** `/song` gains a "Source & provenance" section — the YouTube
  link, its title, channel, duration delta, match confidence — "validate it
  yourself" transparency; `/library` gains an at-a-glance provenance glyph
  (✓ high-confidence · ~ check-me · ∅ pre-provenance). **The QA review loop
  rides D-47's review-session pattern (harness-Claude, $0):** each session
  samples the provenance mart + the duration audit, grades match accuracy,
  and reports the running **pipeline-health metric** (share of corpus with
  verified-consistent provenance + confidence distribution) as a dated
  `evals/runs/` artifact.
- **D-52 — the FULL corpus re-extraction (owner, 2026-07-17: all 796, no
  patchwork).** One uniform pass re-acquires + re-extracts every cached track
  through the D-51 schema with the duration-aware matcher: **schema ships
  first, then the batch** (~11 h worker time, resumable, rate-limited, capped
  batches). Non-destructive by design: per-track atomic swap on SUCCESS only
  (a failed re-extract keeps the old features + gains a flagged provenance
  row); dedup flags respected (twins stay flagged, canonical tracks
  re-extracted); the frozen 77-dim contract untouched (same DSP version —
  this is re-ACQUISITION; features may shift where the source improves, so
  the run ends with the standard post-drain rebuild + a cluster retrain +
  plane-coherence green). Every track exits with uniform provenance — the
  "source not recorded" era ends in one program.

### Epic R — Artists 2.0 (the artist knowledge base)

> **⏸️ DEFERRED (owner, 2026-07-24 — D-58) — the explicit honest deferral that
> satisfies D-55 criterion ③.** Epic R does NOT gate the working prototype. The
> existing artist surface is already credible for a stranger validating the
> thesis: the D-33 DERIVED "your top tracks by X" (0 API calls), genre chips
> with a "known for N of M" honesty caption, acoustic "similar in your library"
> (the honest related-artists replacement), and analyze-on-demand. Epic R adds
> discography depth (MusicBrainz albums/recordings, in-corpus badges) — real
> product value, but **product depth, not platform evidence**, and it introduces
> a second identity system (`mbid` as an attribute) + two tables + a third-party
> client for what is essentially one richer page. Portfolio-wise a defensible
> descope is itself a signal. Revisit as post-prototype enrichment (its own
> appetite gate), not before Phase 5. The D-53/D-54 design below stands, unbuilt,
> for when it's picked up. (One cheap piece already shipped separately: the
> dashboard top-artist cards now link to `/artist/{id}` — session 57.)

- **D-53 — MusicBrainz spine + Spotify garnish, on-demand + cache-forever
  (owner).** The discography truth source is **MusicBrainz** (open, free,
  auth-less, ~1 req/s etiquette, can't be deprecated out from under us):
  artist → release groups (albums, years, types) → recordings (full song
  lists). Spotify garnish rides the STORED artist_meta (images, genres,
  popularity) + the **not-deprecated** `GET /artists/{id}/albums` (10/page,
  research-verified 2026-07-14) for cover art. **Bridge-key discipline:
  `artist_id` (Spotify) stays the key; `mbid` is an attribute** on artist_meta
  (matched by name+score at first fetch, manual-correctable). New tables:
  `artist_albums` (album/release-group grain) + `artist_catalog_tracks`
  (recording grain, matched-to-corpus flag where a recording maps to a cached
  `spotify_track_id`). **Build mode: on-demand + cache forever** — first
  visit to an artist profile fetches + caches (seconds, once ever), the
  analyze-on-demand pattern; a nightly-idle backfill may trickle the corpus
  artists later (config-gated, off by default).
- **D-54 — the artist profile 2.0 surface.** `/artist/{id}` grows: the
  discography section (albums grid w/ years + covers; full song list w/
  in-corpus ✓ badges linking to `/song`), "in your library: N of their M
  known recordings" honesty stats, and the existing derived core (your top
  tracks · similar-in-library · analyze-on-demand) unchanged. **Dashboard
  "YOUR TOP ARTISTS" cards become links to the profiles** (the owner's
  circled screenshot — a one-line template fix that ships EARLY, in the next
  webapp slice, not held for this epic). Guests/anon follow the existing
  viewer/public gates.

**Slices + routing:** Q1 schema+capture (Opus) → Q2 exposure on /song +
/library (Opus) → **Q3 the re-extraction program (Opus build; FABLE signs the
batch plan — an 11-hour data-mutating run)** → Q4 the QA review loop (owner +
harness-Claude, D-47 pattern) · R1 mbid mapping + MusicBrainz client
(Opus; research-expert verifies MB rate/ToS once) → R2 catalog tables +
on-demand fetch (Opus) → R3 the profile 2.0 UI (Opus) → the dashboard-links
fix (rides ANY next webapp slice). Epic Q before Epic R (Q's uniform
provenance feeds R's in-corpus matching).

### The "working prototype" definition of done (D-55, ratified 2026-07-22)

Prototype DONE = **a stranger validates the whole thesis end-to-end,
self-serve, on real data**: ① all six nav surfaces + /chat live across the
anon/guest/authed matrix (✅ today) · ② every rendered track click-through
verifiable to its YouTube source (Q1–Q3; the ∅ tier bounded or gone) · ③ a
credible artist surface (Epic R) or an explicit honest deferral · ④ the
data-quality floor GREEN — both audits ALL-GREEN with the 2 broken
extractions PERMANENTLY fixed by Q3/D-52, not gate-masked · ⑤ grounded,
injection-gated, logged chat (✅ K0–K3) · ⑥ case study + README refreshed to
the current surface · ⑦ the last slice meets the full working-agreement DoD.
Explicitly OUT of "prototype done": K4 uploads, K5/K6, MPD — enrichment, not
prototype. **This bar gates Phase 5: MPD/Spark launches from a
defensibly-complete base, not mid-air.**

**EXIT-DECISION PASS (owner, 2026-07-24 — D-58…D-60; DoD now 5/7, the rest is
the plan below).** Met since ratification: ⑤ (K0–K3), ⑥ (README + case study
refreshed, session 57), ⑦ (QA3, 591 tests). ① holds (guest is the stranger
path). Resolved:
- **② "bounded" RATIFIED (D-58a):** the ∅ tier is *bounded* = features withheld
  from display AND aggregates + counted in `corpus_facts.n_withheld_unvalidated`
  + repairable via D-56. It does NOT have to reach zero — 44 of the withheld
  have no findable source (QA3), so "gone" is unreachable and "bounded, counted,
  repairable" is the honest bar. Met today (40 withheld, counted).
- **③ Epic R DEFERRED (D-58):** the explicit honest deferral above satisfies
  the criterion. Met.
- **④ AMENDED + the two flags resolved.** "Both audits ALL-GREEN" was
  unpassable as written (B4's 6 tracks are *legitimately* >1 h). New wording:
  **no unexplained flags — every true flag is either fixed at the rule or a
  ratified documented advisory, and the 2 broken extractions stay permanently
  fixed (0 tempo-0).** Two committed exit slices carry it:
  - **D-59 — B4: FIX THE AUDIT RULE.** Teach `FEATURE_DISTRIBUTION` that a
    long-form release whose measured duration AGREES with its recorded
    provenance duration is legal, so the flag clears honestly (a
    permanently-true flag trains you to stop reading the audit). data-platform,
    small + a test.
  - **D-60 — B5: BUILD THE cache→staging EXPORTER.** One materialization path
    from the live serving corpus (731) into the batch star-schema so the MCP
    layer + taste map read the same tracks the app does; a plane-agreement
    check joins the audit; `DUPLICATE_TRACKS` clears when the gold plane
    rebuilds from the deduped serving corpus. This is the platform-engineering
    narrative (declare one source of truth, materialize it, assert agreement)
    and it's now a "tracked next slice" the README publicly names. Scope the
    82-col cache-dict ↔ 93-col frozen-fact-contract reconciliation FIRST
    (data-platform consult) — that decides small-vs-large. Bridge key + Parquet
    + frozen 77-dim contract untouched (ground rules).

  **Exit order:** this decision record (③ satisfied now) → D-59 (small) →
  D-60 (the real slice) → re-run both audits ALL-clear → Phase 4.5 EXITS →
  Phase 5 (MPD).

🏁 **PHASE 4.5 HAS EXITED (2026-07-24).** All 7 D-55 criteria met. **D-59
shipped** (B4 was one wrong acquisition — Taylor Swift "TTPD", a 2h source
stored as a 4-min song that slipped the guard on a missing Spotify duration —
NOT legit DJ mixes; quarantined + `implausible_duration` hardened for the
unknown-length case, so the audit rule stayed strict and cleared honestly, not
gate-masked). **D-60 shipped** (the cache→gold catalog exporter: `dim_tracks` +
track-grain `fact_track_features` from the serving cache = 730 canonical,
DUPLICATE_TRACKS cleared; `fact_listening_features` drift plane left as an
honest snapshot per the REAL-data grain call; new `GOLD_PLANE_STALE` agreement
check). **Both audits clear: warehouse ALL FLAGS FALSE, qa_audit 0-failed; 597
tests, CI green.** Corpus: 730 canonical aggregate (TTPD out). Next: **Phase 5
(MPD/Spark)** — launches from a defensibly-complete base, as D-55 intended.

## Phase 5 — MPD (Epic J, un-changed shape, now sequenced)

The saved plan holds (metadata-only, D-26; Spark un-parks on the real 66M rows,
D-27; the dbt/Recce references in `mpd-future-references` memory). Entry
criterion: Phase 3 shipped + public. J0 intake script → J1 Spark co-occurrence
+ track2vec → J2 hybrid reco (acoustic × behavioral — completing the
related-artists replacement) → J3 the honest at-scale benchmark.

## Phase LLM-2 — the re-homed upload path (D-55, 2026-07-22)

**Contents: K4 only** (the D-45 design, unchanged — deferred, not descoped).
Entry = the **APPETITE gate** ("owner appetite / prototype proven"),
deliberately soft: K4 may jump forward at any time. Routing holds from the
table below: **Fable security review first** (a new non-LLM attack surface),
Opus plumbing. **K5/K6 are NOT here** — they are D-46 gated design docs whose
builds land in Phase 6 when the data gate trips (single home, no
double-booking).

## Phase 6 — the ML capstone

On the dataset the app + MPD built: richer clustering/embedding models over the
grown REAL corpus, the hybrid recommender productionized, and whatever K5/K6
gates opened (**their single build-home — D-55**). Scoped properly when Phase
5's data exists — deliberately NOT spec-fixed today (the agile-coach agent
keeps this honest at each phase boundary).

## Sequence (owner-approved 2026-07-14)

**P3.0 → P3.1 → P3.2 → P3.3 → P3.4 → P3.5 → P3.6 → P3.7(flip) → Phase 4 (K0…)
→ Phase 5 (MPD) → Phase 6 (ML).** **AMENDED BY D-55 (2026-07-22):** the live
sequence is now **Phase 4 (K0–K3 ✅ shipped) → Phase 4.5 (Q → R, exits at the
prototype bar) → Phase 5 (MPD/Spark) → Phase LLM-2 (K4, appetite-gated, may
jump forward) → Phase 6 (ML capstone + K5/K6 if the D-46 gates trip).**
Harness additions this session:
`research-expert` + `agile-coach` agents (both registered). Same ground rules
throughout — and one more now standing: **borrowed-time API surfaces are
absent-safe garnish, never load-bearing** (the research brief's doctrine).

## Model routing — Fable vs Opus 4.8 (owner, 2026-07-15)

**The rule: Fable designs, decides, and audits; Opus executes specced slices.**
Expert agents are pinned `model: opus` (their charters' "How you think"
disciplines carry the review quality); `agile-coach` keeps these tags current.

| Roadmap item | Model | Why |
|---|---|---|
| P3.3 Library tabs · P3.4 playlists · P3.5 guest dashboard · P3.6 H5/H6 | **Opus** | File-level specs exist (IA consult + D-37); established page patterns to copy; testable acceptance |
| P3.6 **O2 threshold tuning** (match confidence) | **split** | Opus builds; the corpus-tuned threshold decision is a #19/#24-class judgment — Fable (or owner) signs it |
| P3.7 **L-lite** (case study / README / how-to) | **Opus** | Strong writing from the chronicle as source; owner reviews the narrative |
| P3.7 **L-flip** (gitleaks triage · filter-repo scrub · public flip) | **Fable** | Irreversible + security-adversarial; agile-coach runs the checklist, Fable makes the calls |
| Phase 4 **K0 design** (agentic RAG, tool-use safety, injection evals, go-gates) | **Fable** | Novel architecture + adversarial surface; llm-rag-expert consults ride Opus |
| K1–K3 **builds** (chat plumbing, tool loop, cluster prose) | **Opus** | Execute the K0 spec; evals gate every ship |
| K4 **upload gateway** (now Phase LLM-2, D-55) | **split** | Fable security review first (new non-LLM attack surface); Opus plumbing |
| K2 **injection-eval design** | **Fable** | The eval IS the security boundary |
| Phase 4.5 **Q1/Q2/Q4 + R1–R3 builds** | **Opus** | D-51…D-54 are file-level; established table/mart/page patterns; research-expert fences MusicBrainz once (R1) |
| Phase 4.5 **Q3 re-extraction (D-52) batch plan** | **split** | Opus builds the resumable runner; the ~11h data-mutating batch plan + atomic-swap-on-success policy is a #19/#24-class judgment — **Fable signs before the full run** |
| Phase 5 **J1 modeling design + J3 benchmark interpretation** | **Fable** | Co-occurrence/embedding choices + honest at-scale claims are judgment |
| Phase 5 **J0/J1 ETL execution** | **Opus** | Specced pipeline work with parity/audit gates |
| Phase 6 **ML capstone scoping** | **Fable** | Unscoped by design |

---

# Vision F — part two: the scaling product era (specced 2026-07-29, orchestrator session 63)

**The owner's re-envisioning ask, verbatim goals:** fresh-eyes flaws/strengths
evaluation · gap-filling agents/skills · big fixes + feature additions + method
upgrades · UI/visual/perf as the dataset grows · clusters + extraction stay
updated with new data · per-song FULL feature transparency · full artist-section
overhaul · parallelize queue processing within rate limits · review other
audio-feature sources · THEN the Spark/scale strategy — polish + architecture
designed to scale.

**Provenance of this spec:** five parallel expert consults (webapp,
data-platform, research, agile-coach, dsp — the dsp consult was cut off by a
session limit, respawned narrowed, and its report is folded into F16/F17,
D-64/D-67, and P4.6.5) + the lead's live browser walk. Every number below marked *measured* was verified live
2026-07-29 against the running app / real cache. Delivered as **Phase 4.6**
(platform + freshness + throughput) and **Phase 4.7** (transparency + Epic R +
polish), inserted BEFORE Phase 5. **No renumbering** — Phase 4.5's exit stays
ratified; Phase 5/LLM-2/6 keep their numbers, only their start moves.

## The P4.6.0 evaluation ledger (✅ RATIFIED — owner, 2026-07-29, dispositions accepted as written)

### Strengths stop-list — what part two may NOT "improve"

1. **The honesty layer IS the product** — provenance glyphs linking to the
   exact YouTube recording, "features withheld until source verified" (D-57),
   stated denominators everywhere, no-chorus/verse captions, tier badges
   (measured/derived/experimental). Build more of it, never less.
2. **The acceptance/dedup doctrine** — `match_gate` as the ONE policy,
   filter-then-rank, O4's version-tag rules, quarantine discipline.
3. **Pure-builder webapp discipline** (dict→dict builders, thin routes) and
   **`test_route_matrix.py`** (set-equality route coverage + effects column).
4. **The perf-guard vocabulary** — SQL-shape tripwires asserting WORK DONE,
   the `_population_token` memo derived from data (never writer-bumped),
   `feature_columns()` projection, `/library`'s pagination pattern.
5. **The frozen 77-dim vector + 82-col contract**, the bridge key, absent-safe
   garnish, real-data-only, $0. Non-negotiable as ever.

### Findings (severity-ranked; every disposition is a proposal until ratified)

| # | Finding (evidence class) | Disposition |
|---|---|---|
| F1 | **Cluster plane at 36.7% coverage, e4b descriptions NULL — serving blank blurbs now** (measured). Session 50 fixed this same condition by hand; it regressed in 7 days because the fix was a command, not a trigger. The audit only bounds coverage from ABOVE, so it stays green forever | P4.6.3 (freshness machinery + ratified retrain) |
| F2 | **Two traps make naive retrain automation wrong** (measured): cluster ids SWAP across retrains (legend colors / "home sound" silently invert) and silhouette DROPS as corpus grows (0.176→0.148) so a "must improve" gate freezes the model forever | encoded in D-62 |
| F3 | **Post-drain chain is O(corpus), breaks ~8k tracks** (measured 7s at 1.9k vs 30s poll): full mart rebuild per drain, `refresh_duplicate_flags` runs TWICE, `persist_perceptual` row-by-row | P4.6.4 |
| F4 | **`all_features()` still on 2 request paths** (`/analytics`, `/artist/{id}`) — measured 20× slower / 15× heavier than the existing `feature_columns()`; 4.2 GB transient at 100k | P4.6.2 |
| F5 | **No path from any song to its artist; `/artists` shows 15 of 892 corpus artists, viewer-gated** — largest IA hole, cheapest fix | P4.7.2 (Epic R R1) |
| F6 | **Per-song transparency gap**: 83 numeric features stored, ~9 surfaced; the 3/6/8 summary/radar/signature subsets never state their relationship; the 83 raw columns have NO description anywhere the webapp can read | P4.7.1 (D-66) |
| F7 | **O(corpus) DOM survivors** of the pagination pass: `/recommend` ships 1,895 `<option>`s (unusable control), `/explore` 153 KB scatter with 1,198 gray "not clustered" dots | P4.7.5 |
| F8 | **Threshold/word constants duplicated ×3** (`_BANDS`, `_SIGNATURE_DIMS`, archetype rules) — every one explained in UI prose; Epic R doubles the consumers | P4.7.0 (before R) |
| F9 | **MPD is legally blocked twice over** (verified): dataset no longer downloadable; license grants use "solely as required to prepare your Challenge Result", prohibits "make available" + derived-data commercial use; all mirrors are unlicensed redistribution | D-65 (substitute) |
| F10 | **yt-dlp hygiene**: pin floor ≥2026.2.21 admits CVE-2026-55404 builds (fixed 2026.07.04); the SEARCH path is un-throttled (`--sleep-requests` unset) and is the larger request count; `extract_flat` output is actively churning upstream with no shape test here | P4.6.1 |
| F11 | **Gold exporter silently shrank `dim_tracks`** (dropped `album_release_date`, `album_name`, `explicit`, `is_local`); 17 gold columns undocumented; no flag catches a vanished gold column | P4.6.6 |
| F12 | **Spark does not run on this machine** (verified: PySpark 4.x needs JDK 17+, box has JDK 11; `hadoop.dll` missing) — the parity claim currently rests on Linux CI alone. ~10-min fix, but required before any Phase 5 planning | P4.6.1 |
| F13 | **CI has no secret scan** on a public repo taking weekly commits — history already hid one secret in bytecode (journal #32) | P4.6.1 |
| F14 | **A GET writes**: `/analytics` persists `assign_track` assignments mid-read — currently writing from a 700-track fit | fold into P4.6.3 |
| F15 | **Mobile/touch debt**: hover-only DSP popovers dead on touch, ONE breakpoint (720px), no active-nav state; `/library` row renders a raw Spotify id when meta is gone (lead walk) | P4.7.5 |
| F16 | **Two weak estimators, found by interrogating the corpus** (measured): `tempo_bpm` takes exactly 20 distinct values corpus-wide — the librosa tempogram lag grid (2584.0/lag, lags 15–37), a ~6% quantization error at the fast end, with a FREE fix already stored (median inter-beat interval of `beat_times`: 41 values, named-song checks improve); `estimated_mode` is near coin-flip (50.5% major vs ~65–70% expected for pop/rock — Uprising reads D major, it's D minor). Both fixes move the frozen contracts → v2-gated, never silent | D-67 (v2 candidates, gated) |
| F17 | **DSP method lineage is unversioned in practice**: `DSP_VERSION="77dim-v1"` is a dimensionality label, not a method label, duplicated as a literal in `seed_cache.py`; no audit flag catches a mixed-version corpus; 50 feature rows have no provenance row (no acquisition-side version at all). Upgrade reality measured: 115 tracks can re-extract from LOCAL audio, 1,831 need re-acquisition | D-67 + P4.6.5 |

Scale items measured but deliberately deferred until ~10k: heavy display
columns (`beat_times`+`sections`+`loudness_curve` = 45% of the DB file) →
sidecar; `_population_token` linear scan per request; incremental marts +
`population_n` percentile stamping; DuckDB read layer; mart partitioning
(~500k). Recorded so they're chosen, not forgotten.

## Decisions (D-61…D-67 — ✅ ALL RATIFIED by the owner, 2026-07-29, session 63)

- **D-61 — Epic R un-deferred, superseding D-58.** What changed: the prototype
  bar D-58 protected was met and exited; the corpus is 2.6×; the artist surface
  is now the app's largest gap vs its data (15 shown / 892 known). Scope
  fence: **no MusicBrainz in Epic R** — albums/chronology ride Spotify's
  already-fetched-but-discarded fields (see P4.6.6) with the honest caption
  "release date as Spotify reports it; a remaster reads as its reissue year";
  `mbid` stays out of artist pages entirely (MusicBrainz enters only via
  Phase 5's ISRC bridge if D-65 ratifies). Overrun rule: if R3 overruns one
  session, ship the discography grid and defer the remainder as a numbered
  decision.
- **D-62 — model-freshness policy** (the F1/F2 fix): model rows gain
  `n_trained`/`promoted_at`/`identity_map` (forward-only); the post-drain
  chain **trains always** (cheap, nothing visitor-facing moves) and
  **auto-promotes ONLY identity-stable retrains** (same k, every centroid
  matched above cosine threshold, label words unchanged — ids remapped through
  `identity_map` so cluster 0 keeps being the same SOUND); anything else holds
  for owner ratification via a printed diff (`promote_cluster_model.py`).
  Silhouette is recorded, NEVER a gate. `describe_clusters` is a step of the
  chain, its absence a flag. Old models/assignments are never auto-deleted.
  Triggers (any fires): coverage <0.95 · corpus ≥1.25× `n_trained` · feature
  contract change · >7d + ≥50 new. New audit flags: `CLUSTER_COVERAGE`,
  `CLUSTER_MODEL_STALE`, `CLUSTER_DESCRIPTION_MISSING`,
  `CLUSTER_PROMOTION_PENDING`, `FEATURE_CONTRACT_DRIFT` (+`GOLD_SCHEMA_SHRINK`
  in P4.6.6) — **four go RED on first run; that is the point.** Phase 6 is not
  pre-empted: this is operational retraining of the same model family.
- **D-63 — Vision F exit bar**: ① both audits green INCLUDING the new flags;
  ② a promoted model covering ≥95% of canonical with live descriptions;
  ③ `/song/{id}/features` shipped under the D-66 contract; ④ Epic R R1–R3
  shipped (R4 may defer by numbered decision); ⑤ every UI change carries a
  before/after number or a named defect. NOT in part two: MPD-audio, Epic M,
  instrumentalness, dupe-pruning, K4 (appetite-gated as ever), K5/K6.
- **D-64 — acquisition concurrency policy** — written ONLY after P4.6.5's
  measurement slice. Standing principles it must encode: the governed quantity
  is the **global aggregate request rate** (token bucket), never per-worker
  sleeps; anonymous/no-cookies forever (cookies convert a recoverable IP block
  into account-ban risk); one 429 = global circuit-breaker; parallelism that
  raises aggregate rate is a risk decision the owner signs; DQ throughput
  scales with drain throughput, so quarantine counts join the post-drain
  report. **Corrected by the dsp-expert report (measured): there is NO
  deliberate sleep in the worker path** (the 5–30s delays live only in the
  batch `run_pipeline.py` path) and the real rate is ~14.8s/track p50 — so
  throughput and YouTube request rate are welded one-for-one, and "overlap
  the sleep" was a false premise. The pipeline+threading design below yields
  ~3.5× at a 3.5× request-rate increase — a DIAL, shipped with an
  `ACQUIRE_MIN_INTERVAL_S` pacer defaulting to 15s (today's measured rate,
  i.e. risk-neutral on day one), stepped down only under a 429/error-rate
  monitor. The genuinely risk-free wins ship first: thread-parallel DSP
  (measured 2.08×, GIL released, NO multiprocessing) on the LOCAL-audio
  paths (re-extract, backfills), and the bit-identical shared-STFT refactor
  (~2× on the timbre block, equality-tested, no version bump).
- **D-65 — Phase 5 substrate: MPD → AcousticBrainz.** MPD as specced (D-26/
  D-27, Epic J) cannot proceed (F9). Substitute the **AcousticBrainz CC0 dump**
  (29.46M rows, 2.8 GB, verified downloadable; frozen 2022): same real-data
  Spark-scale portfolio story, zero license entanglement, PLUS what MPD never
  offered — independent ground truth to validate our DSP (ISRC→MBID resolves
  ~95%, ~68% of corpus covered; AB agrees with our tempo where ReccoBeats and
  Deezer both report double-time). **Honest loss, stated in the UI:**
  behavioral ("listened-to alike") similarity has NO legal source today —
  "sounds alike in your library" keeps its precise label. Optional parallel
  track: email Spotify Research for MPD access + written portfolio permission
  (low expected yield). Mirrors are never used. Source verdicts recorded:
  ReccoBeats SKIP (66% coverage, 4% on 2025+, contested provenance — likely a
  redistributed pre-deprecation Spotify snapshot; using it for ML would breach
  the no-training term by proxy, validating ground rule 3); Deezer
  CONDITIONAL-NO (100% coverage but non-commercial terms + anti-download
  clause — previews stay untouched absent an explicit owner reversal);
  Essentia models SKIP (CC BY-NC-SA); SoundStat/Cyanite/GetSongBPM SKIP.
  **"No credible third-party source replaces local DSP" is now a measured
  conclusion, not an assumption — say so in the case study.**
- **D-67 — FEATURE_VERSION policy + v2 candidates (dsp-expert report,
  session 63).** ① `FEATURE_VERSION` moves to `src/dsp/config.py` (the DSP
  module owns the method; store re-exports; the `seed_cache.py` literal
  dies), stamped on BOTH `track_features.dsp_version` (what serves) and
  `track_provenance.dsp_version` (what ran at acquisition), with a
  `FEATURE_VERSION_LOG` dict. ② Bump rule (goes in CLAUDE.md): bump only
  when a stored NUMBER changes; bit-identical refactors ship with an
  equality test instead; promoted display columns get a separate
  `DISPLAY_VERSION` (never force a 77-vector re-extraction). ③ New audit
  flag `MIXED_FEATURE_VERSION` (red on >1 distinct version, message names
  the in-progress ledger during a planned migration). ④ FEATURE_VERSION is
  lineage, NEVER cache invalidation — `_population_token` keeps that job.
  ⑤ The v2 candidate list, all contract-breaking hence gated here: tempo
  from stored `beat_times` median IBI (F16, zero extra compute), temporal/
  bass-weighted mode estimation (F16), HPSS `n_fft=1024` (2.1× on the
  dominant stage, +0.4% drift). Upgrade tiers: Tier A = 115 local-audio
  tracks re-extract with NO re-download (the clean A/B for any new
  estimator); Tier B = 1,831 re-acquisitions via the Q3 machinery
  (`--stale-version` selector) — an irreversible corpus-scale run the owner
  signs with a cost estimate (~7.5h serial, ~2–4h pipelined), honestly
  framed: Tier B re-acquires audio, so the source can change too.
- **D-66 — the transparency contract**: "full" = the 83 numeric cache-dict
  columns + an explicit "outside the dict" callout for promoted columns
  (loudness_curve, beat_times, sections, time_signature, match_confidence).
  ONE source of truth: descriptions live in the DSP layer (`RAW_FEATURE_DOC`
  next to `FeatureGroup`), shipped as `raw_feature_dictionary.parquet` +
  `raw_feature_stats.parquet`, read via the existing mtime-keyed loader. A
  set-equality tripwire re-derives the documented set through the LIVE
  extractor (an 84th feature can't ship undocumented; a removed one can't
  linger). Percentiles come from the SAME twin/validated-filtered population
  as every other surface (parity test). Categorical columns (key/mode) render
  class histograms, never percentiles. MFCC/chroma/contrast blocks render as
  SHAPES with per-coefficient tables nested, captioned "individual
  coefficients aren't interpretable in isolation." The 82-col dict stays a
  point-lookup asset — the route reads ONE row; population stats come from the
  mart.

## Pinned execution parameters (Fable, 2026-07-29 — so Opus builds without a design session)

Owner directive at ratification: *"make all the decisions we can upfront with
Fable now and let Opus do the building after."* These pins close every
judgment call the slices would otherwise escalate:

- **D-62 pins.** *Identity-stable* (auto-promote) = same `k` AND every new
  centroid's best-match old centroid at **cosine ≥ 0.90 in the shared
  z-scaled feature space** (match by Hungarian/greedy-best, no double-use)
  AND each matched pair's label words byte-identical. Anything else →
  `CLUSTER_PROMOTION_PENDING` + printed diff; the owner promotes via
  `promote_cluster_model.py --model N`. The **first retrain after P4.6.3
  ships is expected to be identity-UNSTABLE** (2.6× growth) — it goes to the
  owner with the diff; that is the plan working, not a failure.
- **D-64 pre-signed procedure** (execution needs no further design): pacer
  `ACQUIRE_MIN_INTERVAL_S=15` default. Opus MAY step 15→12→10→7 when the
  prior step held for **≥200 real acquisitions with a 429/"not available"
  rate <1%**; ANY 429 → global circuit-break, revert one step, ≥1 h
  cooldown. Below 7 s, or any multi-process worker, or any cookie use =
  **owner sign-off, never assumed**. Quarantine/DQ counts print in every
  post-drain report while the pacer is below 15.
- **D-67 pin.** `FEATURE_VERSION` stays `77dim-v1` for all of Vision F. The
  F16 v2 candidates (beat-interval tempo, temporal mode, HPSS n_fft) are
  evaluated against the **AcousticBrainz ground truth in Phase 5 J1** (Tier A
  local tracks = the clean A/B) BEFORE any bump is proposed — the bump and
  the Tier-B corpus re-extraction remain owner calls with cost estimates.
- **Epic R pins.** Album grids order by `album_release_date` desc once
  P4.6.6 dates land (track-count order until then); the artist index default
  tab is "All artists" for anon/guest and "Your artists" for viewers; every
  new surface carries its coverage caption (the R5 ceilings) from day one.
- **Standing rule for every Opus slice:** the session-63 expert reports
  (chronicle log) are the implementation reference; where a report and this
  spec disagree, **the spec wins**; where both are silent, follow the named
  house pattern (`/library` pagination, `backfill_popularity.py`, route
  matrix, SQL-shape guards) rather than inventing one.

## The Opus execution plan (build order, ratified 2026-07-29)

| Session | Slices | Definition of done |
|---|---|---|
| **S1 — quick wins** | P4.6.1 + P4.6.2 | gitleaks ✅ (already live, session 63) · yt-dlp pin ≥2026.07.04 + `--sleep-requests` + flat-search shape test · `/analytics`+`/artist` on `feature_columns()` with the SQL-shape guard extended · `/analytics` GET no longer writes · owner installs JDK 17, `parity_check.py` green locally |
| **S2 — freshness + THE RETRAIN** | P4.6.3 | D-62 columns/wiring/flags/tests all green · train-always in the post-drain chain · the retrain runs, its identity-diff prints, owner promotes · `/analytics`+`/explore` captions derived from plotted counts · coverage ≥95% with live descriptions |
| **S3 — post-drain scale + gold/albums** | P4.6.4 + P4.6.6 | chain debounced (measured before/after) · dup refresh dropped · batch persist · silhouette sampled · gold manifest + `GOLD_SCHEMA_SHRINK` · album/release columns captured + backfilled (~48 calls) · both audits green |
| **S4 — transparency** | P4.7.0 + P4.7.1 | `scales.py` + caption-parity tests · `RAW_FEATURE_DOC` + 2 raw marts + `/song/{id}/features` + set-equality doc tripwire · `/song` reorder + subset caption · route-matrix rows · browser-validated 375/1280 |
| **S5 — Epic R** | P4.7.2 → P4.7.3 → P4.7.4 | corpus artist index public/paginated/searchable · artist links from `/library`+`/song` · album grid + chronology w/ remaster caption · artist signature via `acoustic_signature()` + spread + both drift variants w/ honest empty states · D-61 overrun rule enforced |
| **S6 — polish + throughput** | P4.7.5 + P4.6.5 | each polish item ships with its number · P4.6.5 ①risk-free half → ②instrumentation → ③pipeline with ALL named guards + failure drills · D-64 procedure governs any step-down |

Then the **D-63 exit bar**, then **Phase 5 (AcousticBrainz)** — J0 intake
gated on the owner's dataset download.

- **P4.6.0 ✅ this session** — the ledger above + this spec. Exit = owner
  ratifies dispositions + D-61…D-66.
- **P4.6.1 — hygiene batch (Opus):** gitleaks in CI (F13) · yt-dlp pin
  ≥2026.07.04 + `--sleep-requests` on search + flat-search shape contract test
  (F10) · JDK 17 + `hadoop.dll` + local `parity_check.py` green (F12, owner
  installs, ~10 min).
- **P4.6.2 — request-path projections (Opus): ✅ SHIPPED 2026-07-29 (S1,
  commits 893346b/f28d3b9)** — `/analytics` + `/artist/{id}` on
  `feature_columns()` (measured 280 ms/6.5 MB → 54 ms/0.6 MB, 5.1× / 10.3×,
  0 value mismatches, /artist similar-list byte-identical live);
  `test_analytics_population_never_reads_the_heavy_json_columns` extends the
  SQL-shape guard to both routes. **F14 (the `/analytics` GET-write) MOVED to
  P4.6.3** — its specced fix *is* the promotion machinery, so it cannot land
  before it; doing it here would either strand visitors' tracks unassigned
  until S2 or fragment S2's slice.
- **P4.6.3 — model freshness (split: Fable signed D-62, Opus builds):** the
  D-62 columns, train-always wiring, promotion gate, identity remap, the 5
  cluster audit flags + tripwire tests (incl.
  `test_promotion_remap_preserves_cluster_identity`,
  `test_growth_retrain_is_not_blocked_by_lower_silhouette`); THEN the ratified
  retrain on today's corpus with the identity-diff report — the F1 fix, last
  so it can never silently regress again. **+ F14 (moved from P4.6.2):**
  retire the `/analytics` online-assign GET-write once promotion guarantees
  coverage — a read surface must not persist assignments, and after the
  retrain the loop is near-dead anyway.
- **P4.6.4 — post-drain scalability (Opus):** debounce (`max(N new, T min)` +
  always on drain-idle), drop the duplicate `refresh_duplicate_flags`, batch
  `persist_perceptual`, `silhouette_score(sample_size=5000, random_state=42)`
  (kills the only O(N²) step).
- **P4.6.5 — throughput (split; stage ③'s full invariant spec is
  [`docs/PIPELINE_CONCURRENCY_SPEC.md`](PIPELINE_CONCURRENCY_SPEC.md) — F3,
  2026-07-29, incl. the mandatory pre-build red-team gate and the
  don't-build exit; corpus-scale mutations follow
  [`docs/CORPUS_MIGRATION_PLAYBOOK.md`](CORPUS_MIGRATION_PLAYBOOK.md) — F2):** ① the risk-free half first (Opus): DSP thread
  pool for the LOCAL-audio paths + shared-STFT refactor with the
  77-vector equality test + D-67's version plumbing + `MIXED_FEATURE_VERSION`
  flag; ② instrumentation (`extraction_timings` ops table, stage hooks incl.
  the search/download split, duration-normalized p50/p95 report); ③ the
  3-stage single-process pipeline (acquire thread → DSP pool N=2–3 →
  single persist thread; Queue(2) buffer; heartbeat on a daemon ticker) —
  ships ONLY with its named guards: `ACQUIRE_MIN_INTERVAL_S=15` default
  (rate-neutral), hard duration reject in the DSP path BEFORE concurrency
  (MAX_DURATION_SEC only warns today — one slipped DJ set would OOM 3
  jobs), graceful-shutdown buffer drain with attempts decrement, twin-check
  pinned to the serial acquire thread + in-flight id set, all writes through
  the persist thread (SQLite single-writer), `requeue_stale_running` ≥
  buffer_depth × p95. Rate step-downs 15→10→7 are **owner-signed D-64**
  moves under a 429-rate monitor. Failure drills before merge: the slipped
  DJ set, the killed-worker attempts burn, the twin pair in one buffer
  window, the three pinned named-song regressions.
- **P4.6.6 — gold + album capture (Opus):** checked-in gold schema manifest +
  `GOLD_SCHEMA_SHRINK` flag; restore the shrunk `dim_tracks` columns; capture
  `album_id`/`album_type`/`album_release_date` (+`release_date`) in
  `remember_meta` (preserve-if-absent) + `backfill_album_meta.py` (~48 batched
  /tracks calls) — feeds R2 chronology AND Phase 5 overlap explainability;
  describe the 17 undocumented gold columns.

## Phase 4.7 — transparency, Epic R, polish (build order)

- **P4.7.0 — SHIPPED 2026-07-30 (S4a, 96bbf78) — and it caught a live 'Energy' vs 'Loudness' collision:** lift `_BANDS`/
  `_SIGNATURE_DIMS`/archetype thresholds into one `scales.py` with
  caption-parity tests (F8); extract the pager into a shared module.
- **P4.7.1 — SHIPPED 2026-07-30 (S4b, 7ab8230) — all 83 features:** `RAW_FEATURE_DOC` + the two
  raw marts + `GET /song/{track_id}/features` (public, same guards as
  `/song`) + the doc tripwire; `/song` reorder + one caption stating the 3/6/8
  subset relationship + "See all 83 measured features →".
- **P4.7.2 — SHIPPED 2026-07-30 (S5a, 8266426) — /artists 15 -> 902 public:** corpus-scale artist index (grouped by
  `primary_artist_id`, counted name-fallback, never a silent merge), `/artists`
  public + paginated + searchable on the `/library` pattern, "All artists
  (892) | Your artists" tabs; artist names LINK from `/library` + `/song`
  (F5); route-matrix rows for every new route.
- **P4.7.3 — SHIPPED 2026-07-30 (S5b, 27ad2cd) — discography + drift:** per-artist album grid from stored meta
  (cover, counts, mean DSP profile) + chronology once P4.6.6 dates land, with
  the D-61 remaster caption.
- **P4.7.4 — SHIPPED 2026-07-30 (S5c, 2955393) — character + spread:** artist signature via the EXISTING
  `acoustic_signature()` (never a second routine) + spread (range-artist vs
  formula-artist); drift ×2 — chronological (public, needs R2 dates) and
  your-listening via `drift_over_rows` (viewer-only, honest "not enough
  ranked tracks" empty state).
- **P4.7.5 — SHIPPED 2026-07-30 (S6, 6d256ae) — /recommend 166->18 KB, /explore 153->72 KB, both now bounded:** kill
  the 1,895-option seed picker · sample/hex-bin `/explore` above ~600 pts
  (visitor's tracks always on top, sampling captioned) · touch parity +
  ~480px breakpoint + `aria-current` nav · `--fg` CSS var + hover sweep ·
  raw-id library row renders an honest "metadata unavailable" label.

## Phase 5 — AcousticBrainz at scale (D-65 ratified; F1-DESIGNED 2026-07-29, session 64)

**The full executable spec is [`docs/PHASE5_AB_SPEC.md`](PHASE5_AB_SPEC.md)**
(F1 design session: Fable lead + dsp / data-platform / research consults —
written so Opus executes P5-S1…S7 with no further design). Shape: J0a ISRC
supply (D-70, rides P4.6.6) → J0b dump intake (schema contract, 16 hex
buckets, submission grain) → J0.5 batched-MB bridge (D-72) + the coverage
report (pre-registered prediction: 50–62%) → J1 submission dedup (D-71) +
the **concordance** harness (D-68 framing, D-69 taxonomy) + owner-listening
adjudication → J2 DuckDB/Spark parity jobs + the honest benchmark
(pre-registered: DuckDB wins single-node) → J3 writeup + the D-73 three-verdict
F2 memo. Bridge-key rule unchanged: `spotify_track_id` is the only
cross-layer key; MBID is a nullable join attribute (never unique — ~8% of
ISRCs map 2 corpus tracks to one recording), never a second identity.

### F1 decisions (D-68…D-73 — ✅ ALL RATIFIED by the owner, 2026-07-29, session 65)

- **D-68 — the claim discipline:** the harness measures CONCORDANCE between
  two uncalibrated estimators (MetaBrainz's own shutdown post disclaims AB's
  bpm/key quality and confirms no confidence signal exists); "validate"/
  "ground truth" are banned for this plane; disagreement is a hypothesis
  until adjudicated; cross-submission spread (~3.9 rows/recording) is the
  trust filter; the live AB API is borrowed-time garnish (sample-scale
  enrichment only); the CC0 dump is the permanent asset.
- **D-69 — taxonomy + bands + adjudication (pre-registered):** log-ratio
  tempo classes (absolute-BPM bands rejected — they'd score our own grid as
  error), the MB-length version gate BEFORE scoring, key marginals
  (exact/tonic/mode) with PARALLEL as the measured leading weakness (25.1%
  runner-up share — not relative-minor as folklore said), the falsifiable
  double-time prediction (WE_DOUBLE ≥ 3× WE_HALF, publish the refutation if
  wrong), and the 3-stage adjudication (free triage → n=20 owner listening
  per class, insufficient-n refuses a rate → sample-only published refs).
- **D-70 — ISRC supply (P4.6.6 scope amendment):** `TrackMeta.isrc`
  forward-only + preserve-if-absent; rides the already-planned batched
  `/tracks?ids=` backfill at ZERO marginal API cost (measured hole: 109
  ISRCs ≈ 5.6% of corpus — the D-65 ~68% projection was over an attribute
  that didn't exist; journal #61 class). Fix `_build_dim_tracks`'s silent
  drop of requested-but-missing columns (warning + test).
- **D-71 — submission-grain rule:** collapse to one row per MBID by
  `PERCENTILE_DISC(0.5)` (never interpolating median — the cross-engine
  parity anchor), mode w/ lexicographic ties for categoricals,
  `n_submissions` + spread carried; high-spread recordings marked
  `comparable=False` and skipped (precision over recall — a false "our DSP
  is wrong" could wrongly justify D-67's irreversible Tier-B).
- **D-72 — ISRC→MBID resolution:** batched Lucene search 50/request w/
  explicit `limit=100` (the silent-25 degradation is a measured trap), 1.1 s
  pacer, contactful UA, cached responses; multi-hit tie-break = duration ±3 s
  → reproduction-marker rejection (reuse `match_gate` vocabulary) → prefer
  AB-row-present → else `isrc_ambiguous` honest miss.
- **D-73 — the F2 evidence bars (frozen pre-join):** tempo v2 and mode v2
  each face conjunctive bars (agreement deltas w/ bootstrap CI, internal
  beat-grid consistency, named-song pins, mode's tonic-churn guard and
  mediant signal-support precondition) ending in exactly ONE of three
  publishable verdicts: ADOPT v2 (owner-signed, full blast radius named) ·
  KEEP v1 FOREVER · SOFTEN THE CLAIM (confidence display, display-only,
  no re-extraction). Full bars in PHASE5_AB_SPEC §3.
- **D-74 — P4.6.5 stage ③ (the threaded acquisition pipeline) is DECLINED,
  2026-07-31.** The spec's own don't-build exit fires literally:
  `extraction_jobs` holds 1,975 done / 248 failed and **0 queued, 0 running**
  (last activity 2026-07-29) — there is no backlog to drain. More importantly
  the spec's premise was measured and does not hold. Per-track p50 is **14.7 s**
  (n=1,879, consecutive `track_provenance.extracted_at` gaps; p90 20.2 s), and
  it splits: YouTube search 1.2 s + download/ffmpeg ~2–3 s = **~3–4 s
  rate-governed**, against `extract_features` 8.1–12.7 s (HPSS alone 5.26 s)
  plus mel 0.5–0.9 s = **~75–80% local single-threaded CPU**. So the threaded
  pipeline would buy ≤1.25× *and* raise the aggregate request rate by that same
  1.25× — paying the ban-risk toll for the smaller half of the budget.
  **D-64 therefore stays unwritten**: nothing we are building raises the rate.
  The genuinely free win is banked instead: `ThreadPoolExecutor(3)` over
  `extract_features` measured **2.25× with bit-identical `to_summary_vector()`**
  and ZERO YouTube requests, applicable to the network-free paths only (the
  `backfill_*` scripts and `re_extract.py`). NOT built today, because with an
  empty queue it buys nothing until a re-extraction or a corpus growth run is
  actually scheduled — revisit then. **Guardrail if it is ever picked up:**
  `harmonic_ratio` (the 5.26 s HPSS) is a member of the frozen 77-dim vector,
  so "make HPSS cheaper" is a contract change plus full re-extraction (D-67),
  never a throughput tweak; and pool admission must be capped by summed audio
  duration, not job count (the p99 is a 410 s track).

## Sequence

**P4.6.1+P4.6.2 (one quick-win slice) → P4.6.3 (freshness + THE RETRAIN) →
P4.6.6 → P4.7.0 → P4.7.1 → P4.7.2 → P4.7.3 → P4.7.4 → P4.7.5**, with P4.6.4
and P4.6.5 interleaved as capacity allows (4.6.5's measurement can run any
time; its build waits for D-64). Phase 5 (re-substrated) after the D-63 exit
bar. Phase LLM-2 and Phase 6 unchanged.

**Model routing additions:** P4.6.3 trigger/identity policy + D-64 + any
guardrail-doc edit = **Fable**; all other 4.6/4.7 slices = **Opus** on this
spec's file-level pointers (the expert reports in session-63's log carry the
implementation detail).
| Any new vision/spec, security review, or surprising-behavior debugging | **Fable** | The #19/#25-class problems — where the model must fight its own gut |
