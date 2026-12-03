"""
test_prompt_contract.py — the RTCROS contract (D-48). The verify-and-retry
teeth are what the probe demanded; test them directly (synthetic, no LLM).
"""

from __future__ import annotations

from .prompt_contract import (
    PROMPT_VERSION,
    build_system,
    is_empty_reply,
    reply_text,
    verify_citations,
)

_GROUND = ("Taste drift (recent vs all-time): Major drift (genre shift). "
           "Top artists: Nova Rills; Iron Harbor.")


def test_build_system_is_one_encoding_per_mode():
    for mode in ("adhoc", "story", "profile"):
        sys = build_system(mode)
        assert "ROLE:" in sys and "STOP:" in sys and "cited" in sys
        # cited is required BEFORE the answer field (copy-anchoring)
        assert sys.index('"cited"') < sys.index('"' + {
            "adhoc": "answer", "story": "answer", "profile": "narrative"}[mode] + '"')
    assert PROMPT_VERSION == "rtcros-v2"
    # the no-internal-names rule applies to EVERY mode, not just clusters
    for mode in ("adhoc", "story", "profile"):
        assert "NEVER write an internal column name" in build_system(mode)


def test_verify_drops_hallucinated_citations():
    # the probe's exact failure: gemma4 "cited" a paraphrase not in the grounding
    parsed = {"cited": ["Major drift (genre shift or genre new discovery phase)",
                        "Nova Rills"],
              "answer": "Your Nova Rills listening shows change."}
    v = verify_citations(parsed, _GROUND, "adhoc")
    assert "Nova Rills" in v["verified"]                       # real citation kept
    assert all("genre new discovery" not in c for c in v["verified"])  # hallucination dropped


def test_verify_flags_claimed_but_unsaid_citations():
    parsed = {"cited": ["Iron Harbor", "Nova Rills"],
              "answer": "You lean toward Iron Harbor lately."}  # Nova Rills claimed, not said
    v = verify_citations(parsed, _GROUND, "adhoc")
    assert v["ok"] is False and v["missing"] == ["Nova Rills"]


def test_verify_ok_when_answer_contains_its_citations():
    parsed = {"cited": ["Iron Harbor"], "answer": "You lean toward Iron Harbor."}
    assert verify_citations(parsed, _GROUND, "adhoc")["ok"] is True


def test_story_mode_is_flat_answer():
    # K1c: story mode uses the FLAT "answer" field (gemma4 chokes on nested arrays)
    from .prompt_contract import answer_field
    assert answer_field("story") == "answer"
    assert reply_text({"answer": "You run bright, exploring new sounds."}, "story") \
        == "You run bright, exploring new sounds."


def test_reply_text_tolerates_a_sectioned_list():
    # defensive: if a reply ever comes back as sections, join rather than blank
    parsed = {"answer": [{"heading": "Sound", "text": "You run bright."},
                         {"heading": "Drift", "text": "You are exploring."}]}
    txt = reply_text(parsed, "story")
    assert "You run bright." in txt and "You are exploring." in txt


def test_is_empty_reply_guards_blank_and_unparsed():
    assert is_empty_reply(None, "adhoc") is True                 # unparseable
    assert is_empty_reply({"answer": ""}, "adhoc") is True        # blank (the probe's T4)
    assert is_empty_reply({"answer": "ok"}, "adhoc") is False
    assert is_empty_reply({"story": []}, "story") is True         # no sections


def test_story_degrades_when_the_model_transcribes_the_glossary():
    """2026-12-03, caught on the live site: the chat's OPENING story quoted the
    feature dictionary back at the visitor ("the rms_mean represents Root Mean
    Square energy… replacing Spotify's deprecated 'energy' field").

    The grounding carries the glossary so the model knows what a column means,
    not so it can recite it. `describe_cluster` already degraded on this exact
    failure; the story path had no check, and the story is the first thing
    anybody reads. Assert the guard, not the prose.
    """
    from .rag import TasteRAG

    class _FS:
        def feature_glossary(self, names):
            return {n: f"{n} means something" for n in names}

    rag = TasteRAG(feature_store=_FS(), model="ollama:test-model")
    leaked = ("Your rms_mean is high and your spectral_centroid_mean is bright, "
              "replacing Spotify's deprecated energy field.")
    rag._grounded_reply = lambda *a, **k: {           # noqa: SLF001 — the seam
        "text": leaked, "cited": [], "raw": leaked}
    out = rag.story({"profile": {"message": "Across your tracks: upbeat."}})
    assert out["source"] == "fallback", "a jargon-leaking story must not ship"
    assert "rms_mean" not in out["answer"]

    clean = "Your sound is loud and bright, and it has got brighter since spring."
    rag._grounded_reply = lambda *a, **k: {           # noqa: SLF001
        "text": clean, "cited": [], "raw": clean}
    ok = rag.story({"profile": {"message": "Across your tracks: upbeat."}})
    assert ok["source"] == "llm" and ok["answer"] == clean


def test_the_story_grounding_carries_no_feature_glossary():
    """2026-12-03: the story is about the listener, not about column names.

    The glossary belongs to the ad-hoc path, where somebody may actually ask
    what a feature means. Sent in the STORY's data block it became material to
    report — every live story closed by reciting the dictionary. Assert the
    grounding, because that is the cause; the jargon guard is only the backstop.
    """
    from .rag import TasteRAG

    captured = {}

    class _FS:
        def feature_glossary(self, names):
            return {"rms_mean": "perceived loudness"}

    rag = TasteRAG(feature_store=_FS(), model="ollama:test-model")

    def _spy(mode, grounding, directive):
        captured["grounding"] = grounding
        return {"text": "Your sound is loud and bright.", "cited": [], "raw": "x"}

    rag._grounded_reply = _spy                        # noqa: SLF001 — the seam
    rag.story({"profile": {"message": "Across your tracks: upbeat."}})
    assert "rms_mean" not in captured["grounding"]
    assert "perceived loudness" not in captured["grounding"]
