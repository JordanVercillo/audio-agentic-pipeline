"""
test_privacy_boundary.py — the V1 privacy tripwire (D-99).

`privacy.html` tells a visitor: "If you are not the owner, nothing you listen to
is written down." That sentence is only worth printing if something fails when it
stops being true, so these tests are the sentence, executable.

The exposure they guard against was real and shipped: the corpus is ONE shared
table with no per-user attribution, `/library` `/artists` `/song` serve it
PUBLICLY (D-18/D-40), and `build_dashboard_context` wrote 150 track names plus
the visitor's top artists into it on EVERY authed dashboard load. So logging in
to look at your own taste copied your listening history onto a public web page,
while the privacy page promised it was "never written to a database".

The fix is a write gate, not a scrub: only the owner's session may write. These
tests assert the gate from both sides (the owner still writes — a gate that
blocks everyone is not a feature) and then assert the END-TO-END property a
visitor actually cares about: their names do not appear on the public pages.

V2 replaces this with a membership fact at (user × track) (D-92). Until then,
this file is the privacy model.
"""

from __future__ import annotations

import pandas as pd
import pytest
from sqlalchemy import text

from . import config
from .app import build_dashboard_context

_OWNER_ID = "the_owner"
_VISITOR_TRACKS = ["vis_trk_1", "vis_trk_2", "vis_trk_3"]
_VISITOR_SONG = "Confession Of A Private Playlist"
_VISITOR_ARTIST = "Somebody Elses Favourite Band"


def _count(cache, table: str) -> int:
    with cache.engine.begin() as conn:
        return conn.execute(text(f"select count(*) from {table}")).scalar_one()


def _stub_spotify(monkeypatch):
    """A fake Spotify client whose rows are unmistakably the VISITOR's."""

    def fake_tracks(time_range, limit=20, sp=None):
        return pd.DataFrame({
            "spotify_track_id": _VISITOR_TRACKS,
            "track_name": [f"{_VISITOR_SONG} {i}" for i in range(3)],
            "artist_names": [_VISITOR_ARTIST] * 3,
            "rank": [1, 2, 3],
            "album_image_url": [None] * 3,
            "primary_artist_id": ["vis_artist"] * 3,
            "popularity": [10, 20, 30]})

    def fake_artists(time_range="medium_term", limit=12, sp=None):
        return pd.DataFrame({
            "artist_id": ["vis_artist"], "artist_name": [_VISITOR_ARTIST],
            "genres": ["secret genre"], "followers": [1], "popularity": [1],
            "image_url": [None]})

    monkeypatch.setattr("src.webapp.app.fetch_top_tracks", fake_tracks)
    monkeypatch.setattr("src.webapp.app.fetch_top_artists", fake_artists)


@pytest.fixture()
def cache(tmp_path):
    from ..store.cache import FeatureCache
    c = FeatureCache(url=f"sqlite:///{tmp_path / 'privacy.db'}")
    yield c
    c.close() if hasattr(c, "close") else None


def test_non_owner_dashboard_writes_nothing(monkeypatch, cache):
    """The sentence on /privacy, as an assertion."""
    _stub_spotify(monkeypatch)
    before = {t: _count(cache, t) for t in
              ("track_meta", "extraction_jobs", "artist_meta")}

    ctx = build_dashboard_context(client=object(), cache=cache, persist=False)

    after = {t: _count(cache, t) for t in
             ("track_meta", "extraction_jobs", "artist_meta")}
    assert after == before, (
        "a non-owner dashboard load wrote to the shared corpus: "
        f"{ {k: (before[k], after[k]) for k in before if before[k] != after[k]} }")
    # And the visitor still got a real dashboard out of it — the gate must not
    # be implemented by refusing to answer.
    assert len(ctx["ranges"]) == 3
    assert [t["name"] for t in ctx["ranges"][0]["tracks"]]
    assert ctx["coverage"]["analyzing"] == 0   # nothing queued on their behalf


def test_owner_dashboard_still_grows_the_corpus(monkeypatch, cache):
    """The other side of the gate: a gate that blocks everyone is not a feature."""
    _stub_spotify(monkeypatch)
    build_dashboard_context(client=object(), cache=cache, persist=True)
    assert _count(cache, "track_meta") == len(_VISITOR_TRACKS)
    assert _count(cache, "extraction_jobs") == len(_VISITOR_TRACKS)
    assert _count(cache, "artist_meta") == 1


def test_persist_defaults_to_fail_closed(monkeypatch, cache):
    """The default must be the SAFE one.

    This test used to pin `persist=True` and justified it with "the CLI pipeline
    calls this with two arguments" — which was wrong: grepping the repo, the one
    and only production caller is the `/dashboard` route, and it always passes
    `persist=` explicitly. So the default protected nothing and quietly meant
    "write", which is fail-OPEN on the single parameter `/privacy` describes as
    failing closed. A future second caller — a refresh endpoint, a pre-warm job —
    would have inherited writing without anyone choosing it.
    """
    _stub_spotify(monkeypatch)
    build_dashboard_context(client=object(), cache=cache)
    assert _count(cache, "track_meta") == 0, "the default must not write"
    assert _count(cache, "extraction_jobs") == 0
    assert _count(cache, "artist_meta") == 0


def _temp_app(monkeypatch, tmp_path, name):
    """A TestClient whose cache is a TEMP database.

    The first version of this file set `WEBAPP_CACHE_URL`, which **nothing
    reads** — the cache reads `DATABASE_URL` (`src/store/cache.py`). So these
    tests ran against the live `data/feature_cache.db`: not hermetic, and far
    worse, had the write gate ever regressed the fake visitor's rows would have
    been written into the owner's real corpus by the very test meant to catch
    it. Patch the `_feature_cache` seam instead, which is what the rest of the
    suite does.
    """
    from fastapi.testclient import TestClient

    from ..store.cache import FeatureCache
    from .app import create_app

    monkeypatch.setenv("SPOTIPY_CLIENT_ID", "cid")
    monkeypatch.setenv("WEBAPP_OWNER_SPOTIFY_ID", _OWNER_ID)
    tc = FeatureCache(url=f"sqlite:///{tmp_path / name}")
    monkeypatch.setattr("src.webapp.app._feature_cache", lambda: tc)
    return TestClient(create_app(), base_url="http://testserver.local"), tc


def _become(client, *, owner: bool, guest: bool = False):
    """Install a session cookie for the given persona (clearing the jar first —
    two cookies named the same is how an identity switch silently keeps the
    previous user)."""
    from .app import _signer, _store

    sid = _store.new()
    sess = _store.get(sid)
    if guest:
        sess["is_guest"] = True
    else:
        sess["token"] = {"access_token": "x"}
        sess["me_id"] = _OWNER_ID if owner else "definitely_not_the_owner"
    client.cookies.clear()
    client.cookies.set(config.SESSION_COOKIE, _signer.sign(sid))
    return sid


def test_public_pages_never_show_a_visitors_names(monkeypatch, tmp_path):
    """End-to-end: the property a visitor actually cares about.

    Seed a NON-OWNER authed session, load the dashboard (the write path), then
    ask the PUBLIC pages — as an anonymous visitor, fresh cookie jar — whether
    any of those names came out the other side.
    """
    _stub_spotify(monkeypatch)
    client, tc = _temp_app(monkeypatch, tmp_path, "e2e.db")
    _become(client, owner=False)

    r = client.get("/dashboard")
    assert r.status_code == 200, r.status_code
    assert _VISITOR_SONG in r.text, "the visitor should still see their OWN dashboard"
    assert _count(tc, "track_meta") == 0, "the dashboard wrote to the corpus"

    client.cookies.clear()                       # now be a stranger
    for path in ("/library", "/artists"):
        page = client.get(path)
        assert page.status_code == 200, (path, page.status_code)
        assert _VISITOR_SONG not in page.text, f"{path} leaked a visitor's track name"
        assert _VISITOR_ARTIST not in page.text, f"{path} leaked a visitor's artist"


def test_the_dashboard_tells_a_non_owner_the_truth(monkeypatch, tmp_path):
    """The write gate made a sentence on the page false.

    The empty state said "Your songs are being analyzed — their acoustic
    features will appear here as each one finishes." After D-99 nothing of a
    non-owner's is queued, so that promise never comes true: they would sit on
    a dashboard waiting for a worker that was never given their songs. Honest
    copy is part of the gate, not decoration — the privacy claim and the UI
    claim have to agree.
    """
    _stub_spotify(monkeypatch)
    client, _ = _temp_app(monkeypatch, tmp_path, "copy.db")

    _become(client, owner=False)
    visitor = client.get("/dashboard")
    assert visitor.status_code == 200
    assert "being analyzed" not in visitor.text, (
        "a non-owner was promised an analysis that will never be queued")
    assert "corpus is the owner's listening history" in visitor.text
    assert "Nothing of yours is queued" in visitor.text

    _become(client, owner=True)
    owner = client.get("/dashboard")
    assert owner.status_code == 200
    # The owner's songs ARE queued, so they get the live progress affordance a
    # non-owner must never see -- polling a worker nobody fed on their behalf.
    assert "Analyzing your library" in owner.text
    assert "Analyzing your library" not in visitor.text


def test_the_chat_log_does_not_retain_a_visitors_track_and_artist_names(
        monkeypatch, tmp_path):
    """The blocker this file missed on its first pass.

    `/chat` is viewer-gated, and the grounding it sends the model carries the
    visitor's own "Top artists:" / "Top tracks (…)" lines. `_log_turn` persisted
    that verbatim for 90 days — so logging in and opening the chat put a
    non-owner's listening history in the database on the same day `/privacy`
    said their names never go there. Correct for the model to see, wrong to keep.

    What must SURVIVE redaction is everything the D-47 flywheel grades, so this
    asserts both directions: the names are gone, the derived context is not.
    """
    _stub_spotify(monkeypatch)
    client, tc = _temp_app(monkeypatch, tmp_path, "chatlog.db")
    _become(client, owner=False)

    assert client.get("/dashboard").status_code == 200   # builds session["taste"]
    assert client.get("/chat").status_code == 200         # logs a story turn

    turns = tc.recent_chat_turns()
    assert turns, "no turn was logged at all — this test would pass vacuously"
    for t in turns:
        ctx = str(t.get("rendered_context") or "")
        assert _VISITOR_SONG not in ctx, f"chat_log retained a track name: {t}"
        assert _VISITOR_ARTIST not in ctx, f"chat_log retained an artist: {t}"
    allctx = " ".join(str(t.get("rendered_context") or "") for t in turns)
    assert "withheld from the log" in allctx, "redaction should leave its marker"
    assert "Analyzed songs" in allctx, "the derived grounding must survive redaction"

    # SCOPE, deliberately: this asserts the GROUNDING — the bulk listening
    # history, dozens of names the visitor never typed. It does NOT assert the
    # question or the reply, and those genuinely can contain a name: the
    # fallback answer here is "Your most-played artist is <artist>".
    #
    # We keep those two, because the reply is the thing the review flywheel
    # grades and an answer you did not store is an answer you cannot grade. That
    # is a disclosed trade, not an oversight — /privacy says the question and the
    # reply are kept as written for 90 days and that a name can be in them, and
    # the test below pins that sentence. The distinction worth holding onto: a
    # visitor asking one question is not consent to retain their whole library.


def test_the_owner_s_own_chat_turns_are_logged_in_full(monkeypatch, tmp_path):
    """The other side of it: redaction must not blind the review flywheel on the
    turns it mostly grades. The owner's corpus IS the portfolio, and their names
    are already public on /library."""
    _stub_spotify(monkeypatch)
    client, tc = _temp_app(monkeypatch, tmp_path, "ownerlog.db")
    _become(client, owner=True)

    assert client.get("/dashboard").status_code == 200
    assert client.get("/chat").status_code == 200

    ctx = " ".join(str(t.get("rendered_context") or "")
                   for t in tc.recent_chat_turns())
    assert ctx, "the owner's turn was not logged"
    assert "withheld from the log" not in ctx
    assert _VISITOR_ARTIST in ctx, "the owner's grounding should be kept in full"


def test_queue_and_playlists_are_owner_only(monkeypatch, tmp_path):
    """/queue is an OPS view (D-100): a backlog for a worker only the owner can
    feed. /playlists writes names into the public corpus. Neither is for a
    visitor, and both fail closed."""
    client, _ = _temp_app(monkeypatch, tmp_path, "q.db")

    for persona in ({"owner": False}, {"owner": False, "guest": True}):
        _become(client, **persona)
        for path in ("/queue", "/playlists"):
            r = client.get(path, follow_redirects=False)
            assert r.status_code == 303, (persona, path, r.status_code)
            assert r.headers["location"] in ("/library", "/"), (persona, path)

    _become(client, owner=True)
    assert client.get("/queue", follow_redirects=False).status_code == 200


def test_privacy_page_does_not_make_the_old_false_promise(monkeypatch, tmp_path):
    """The page said listening data was 'never written to a database'. It was.
    Then this release replaced it with 'your track and artist names never enter
    the database', which the chat log falsified. Pin BOTH retractions — the
    second one is the reminder that a categorical claim is the risky shape."""
    client, _ = _temp_app(monkeypatch, tmp_path, "p.db")
    text_ = client.get("/privacy").text
    assert "never written to a database" not in text_
    assert "nothing about you remains" not in text_
    assert "never enter the database" not in text_
    # and it must still say the true things
    assert "not the owner" in text_
    assert "90 days" in text_
