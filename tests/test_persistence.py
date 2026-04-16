import os
import sqlite3
import tempfile

import pytest

from persistence import PersistenceError, SQLiteStateStore


def test_fresh_store_initializes_schema_and_user_version():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.remove(path)
    try:
        SQLiteStateStore(path)
        with sqlite3.connect(path) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert version == 1
        assert {"playlist_entries", "history_entries", "allowed_genres"}.issubset(tables)
    finally:
        if os.path.exists(path):
            os.remove(path)


def test_playlist_history_and_genres_roundtrip():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        store = SQLiteStateStore(path)
        track = {
            "id": "track-1",
            "name": "Song 1",
            "duration_ms": 120000,
            "uri": "spotify:track:track-1",
            "artists": [{"name": "Artist 1", "id": "artist-1"}],
        }
        store.add_playlist_entry(track)
        store.upsert_history_entry("track-1", "alice", "pop")
        store.replace_allowed_genres(["pop", "rock"])

        reloaded = SQLiteStateStore(path)
        playlist = reloaded.load_playlist()
        history = reloaded.load_history()
        genres = reloaded.load_allowed_genres()

        assert len(playlist) == 1
        assert playlist[0]["id"] == "track-1"
        assert history["track-1"] == {"user": "alice", "genre": "pop"}
        assert set(genres) == {"pop", "rock"}
    finally:
        os.remove(path)


def test_incompatible_schema_fails_clearly():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        with sqlite3.connect(path) as conn:
            conn.execute("PRAGMA user_version = 1")
            conn.commit()

        with pytest.raises(PersistenceError, match="Missing required table"):
            SQLiteStateStore(path)
    finally:
        os.remove(path)
