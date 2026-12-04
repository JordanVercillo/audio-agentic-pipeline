# Deletion log

Code removed from this repo, and how to get it back.

**The rule (owner, 2026-07-31): nothing is archived in-tree.** No `legacy/`
parking, no commented-out blocks, no "keep it for the portfolio". Git already
is the archive — a file that no longer earns its place is deleted, and its
entry here records what it was, why it went, and the exact commit to restore
it from.

Why a log at all: `git log` answers "what changed" but not "why was this
capability dropped, and was it ever load-bearing?". A reader six months from
now finds an empty `src/search/` and has no way to know whether FAISS was
abandoned or never worked. That question is what this file answers.

**To restore anything below:**

```bash
git show <last-commit-containing>:<path> > <path>   # one file, into the tree
git checkout <last-commit-containing> -- <path>     # same, staged
```

---

## 2026-12-03 — the single-shot `/ask` LLM surface (V1 simplification)

**Deleted:** `src/webapp/templates/ask.html` · the `POST /ask` route in
`src/webapp/app.py` (~20 lines) · the `/ask` form block in `dashboard.html` ·
its five tests in `test_webapp.py` · its row in the route matrix and the
`ask_form` marker.

**Last commit containing it:** the commit immediately before this entry
(`git log -1 --format=%H -- src/webapp/templates/ask.html`).

**What it was.** The FIRST LLM surface built here: a one-box question form on
the dashboard that posted a question, called `TasteRAG.answer()` once, and
rendered the reply on its own page. No history, no tools.

**Why it went.** `/chat` does the same grounded Q&A with a tool loop over the
governed marts, conversation history, and the prompt-injection gate. Keeping
both meant two different answers to "what's my vibe lately?" depending on which
box the visitor typed into, two surfaces to explain, and — the part that
mattered for an external reviewer — the *weaker* of the two being the one
offered first, right at the top of the dashboard.

**What was NOT removed.** `TasteRAG.answer()` is untouched: it powers `/chat`'s
ad-hoc turns and the golden eval set still grades it under the `ask` case kind.
Nothing lost a capability; one duplicate doorway closed.

**Not a deletion, but recorded here because a reader will look:** `/queue` and
`/playlists` were **gated to the owner**, not deleted (D-99/D-100) — `/queue` is
an operations view with no visitor value, and a playlist import writes names into
the publicly-served corpus. `/classify` was **kept** despite being an LLM
surface: it is the graded structured-output case in the golden set, so deleting
the route would have left `TasteRAG.classify()` measured but unshipped.

---

## 2026-07-31 — the dormant FAISS vector-search stack

**Deleted:** `src/search/faiss_store.py` (355 lines) ·
`src/search/pipeline.py` (224) · `src/search/test_search.py` (229) ·
`src/search/test_search_stack_is_dormant.py` (the guard that enforced their
dormancy — obsolete once they were gone)

| | |
|---|---|
| **Last commit containing them** | `9a42a1a` (2026-07-31) |
| **Last commit that modified them** | `48ae692` (2026-07-04, "P6: ruff lint config + fixes") |
| **Introduced in** | `b199022` |
| **Restore** | `git checkout 9a42a1a -- src/search/faiss_store.py src/search/pipeline.py` |

**What they were.** A FAISS (Meta's vector-similarity library) index over the
77-dim acoustic fingerprints, plus the DAG around it:

- `FAISSStore` — build / persist / load an index, add vectors keyed by the
  bridge key, k-NN search with cosine or L2.
- `pipeline.build_index_from_features` / `build_index_from_embeddings` /
  `find_similar_tracks` / `visualize_collection` — warehouse → index → query →
  UMAP projection → plot.
- `test_search.py` — a synthetic end-to-end smoke script.

**Why deleted.**

1. **Nothing imported them.** Verified by AST scan across `src/`, `scripts/`
   and `spark/` on 2026-07-31: zero importers outside `src/search/` itself.
   They were not disabled or feature-flagged — simply never wired up.
2. **The app answers this question a different way.** Live "similar tracks" is
   plain `math.dist` over a projected plane in `src/store/cache.py`, measured
   at **7.7 ms** on the ~1,900-track corpus. FAISS pays off at millions of
   vectors; at this scale the index build alone costs more than the scan.
3. **They read as tested and were not.** `test_search.py` defined
   `run_smoke_test()` — not a `test_*` name, so pytest never collected it. Both
   modules sat at **0.0% coverage** in the first CI baseline (2026-07-31) while
   a file named `test_search.py` sat beside them.
4. **Keeping them was the same defect as a stale README number** — code
   asserting a capability the product does not have. The owner's call
   (2026-07-31): don't keep code for the portfolio story.

**Removed with them:** the `faiss-cpu>=1.7.0` dependency (no `import faiss`
remained anywhere), the `_LAZY` / `__all__` entries in `src/search/__init__.py`,
and the FAISS-only fields on `VectorStoreConfig`.

**Kept:** `src/search/visualizer.py` and `src/search/config.py` — `compute_umap`
IS live (`src/analysis/clustering.py` uses it for the taste map, and
`scripts/build_taste_map.py` is a documented run command). Tests were added the
same day.

**If vector search is ever wanted again**, restore is one command — but prefer
rebuilding against the current feature store rather than resurrecting a 2026-07
design that predates the perceptual plane, the bridge-key composite keys and
the D-66 transparency contract.
