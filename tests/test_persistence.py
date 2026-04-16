import os
import sqlite3
import tempfile

from persistence import PersistenceError, SQLiteStateStore


def test_fresh_store_initializes_v2_schema_and_user_version():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.remove(path)
    try:
        SQLiteStateStore(path)
        with sqlite3.connect(path) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert version == 3
        assert {"song_requests", "settings"}.issubset(tables)
    finally:
        if os.path.exists(path):
            os.remove(path)


def test_rules_settings_and_requests_roundtrip():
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
        request_id = store.create_request(track, "alice", "pop", "pending")
        store.set_request_state(request_id, "approved", actor="admin")
        store.replace_rules({"blocked_artists": ["Artist 2"], "max_approved_queue_length": 5})
        store.set_system_mode("party")

        reloaded = SQLiteStateStore(path)
        requests = reloaded.get_requests(states=["approved"])
        rules = reloaded.get_rules()
        mode = reloaded.get_system_mode()

        assert len(requests) == 1
        assert requests[0]["track_id"] == "track-1"
        assert rules["blocked_artists"] == ["Artist 2"]
        assert rules["max_approved_queue_length"] == 5
        assert mode == "party"
    finally:
        os.remove(path)


def test_incompatible_schema_fails_clearly():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        with sqlite3.connect(path) as conn:
            conn.execute("PRAGMA user_version = 3")
            conn.commit()

        try:
            SQLiteStateStore(path)
            assert False, "Expected PersistenceError"
        except PersistenceError as exc:
            assert "Missing required table" in str(exc)
    finally:
        os.remove(path)
