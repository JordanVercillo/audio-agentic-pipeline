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


def test_persist_defaults_to_true_so_the_pipeline_is_unaffected(monkeypatch, cache):
    """The CLI pipeline and the owner path call this with two arguments."""
    _stub_spotify(monkeypatch)
    build_dashboard_context(client=object(), cache=cache)
    assert _count(cache, "track_meta") == len(_VISITOR_TRACKS)


def test_public_pages_never_show_a_visitors_names(monkeypatch, tmp_path):
    """End-to-end: the property a visitor actually cares about.

    Seed a NON-OWNER authed session, load the dashboard (the write path), then
    ask the PUBLIC pages — as an anonymous visitor, fresh cookie jar — whether
    any of those names came out the other side.
    """
    from fastapi.testclient import TestClient

    from .app import _signer, _store, create_app

    monkeypatch.setenv("SPOTIPY_CLIENT_ID", "cid")
    monkeypatch.setenv("WEBAPP_OWNER_SPOTIFY_ID", "the_owner")
    monkeypatch.setenv("WEBAPP_CACHE_URL", f"sqlite:///{tmp_path / 'e2e.db'}")
    _stub_spotify(monkeypatch)

    app = create_app()
    client = TestClient(app, base_url="http://testserver.local")

    sid = _store.new()
    sess = _store.get(sid)
    sess["token"] = {"access_token": "x"}
    sess["me_id"] = "definitely_not_the_owner"   # pre-resolved → no /me call
    client.cookies.set(config.SESSION_COOKIE, _signer.sign(sid))

    r = client.get("/dashboard")
    assert r.status_code == 200, r.status_code
    assert _VISITOR_SONG in r.text, "the visitor should still see their OWN dashboard"

    client.cookies.clear()                       # now be a stranger
    for path in ("/library", "/artists"):
        page = client.get(path)
        assert page.status_code == 200, (path, page.status_code)
        assert _VISITOR_SONG not in page.text, f"{path} leaked a visitor's track name"
        assert _VISITOR_ARTIST not in page.text, f"{path} leaked a visitor's artist"


def test_queue_is_owner_only(monkeypatch, tmp_path):
    """/queue is an OPS view (D-100): a backlog for a worker only the owner can
    feed. A non-owner is redirected instead of shown someone else's pending work."""
    from fastapi.testclient import TestClient

    from .app import _signer, _store, create_app

    monkeypatch.setenv("SPOTIPY_CLIENT_ID", "cid")
    monkeypatch.setenv("WEBAPP_OWNER_SPOTIFY_ID", "the_owner")
    monkeypatch.setenv("WEBAPP_CACHE_URL", f"sqlite:///{tmp_path / 'q.db'}")

    client = TestClient(create_app(), base_url="http://testserver.local")
    sid = _store.new()
    sess = _store.get(sid)
    sess["token"] = {"access_token": "x"}
    sess["me_id"] = "definitely_not_the_owner"
    client.cookies.set(config.SESSION_COOKIE, _signer.sign(sid))

    r = client.get("/queue", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/library"

    r = client.get("/playlists", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/library"


def test_privacy_page_does_not_make_the_old_false_promise(monkeypatch, tmp_path):
    """The page said listening data was 'never written to a database'. It was.
    Pin the retraction so the sentence cannot come back."""
    from fastapi.testclient import TestClient

    from .app import create_app

    monkeypatch.setenv("SPOTIPY_CLIENT_ID", "cid")
    monkeypatch.setenv("WEBAPP_CACHE_URL", f"sqlite:///{tmp_path / 'p.db'}")
    client = TestClient(create_app(), base_url="http://testserver.local")
    text_ = client.get("/privacy").text
    assert "never written to a database" not in text_
    assert "nothing about you remains" not in text_
    # and it must still say the true thing, in the owner's own framing
    assert "not the owner" in text_
