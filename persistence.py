import json
import logging
import sqlite3
import threading


class PersistenceError(Exception):
    pass


class SQLiteStateStore:
    CURRENT_SCHEMA_VERSION = 3
    REQUEST_STATES = {"pending", "approved", "rejected", "playing", "played"}

    def __init__(self, db_path):
        self.db_path = db_path
        self.logger = logging.getLogger("megahard.persistence")
        self._lock = threading.Lock()
        self._initialize_schema()

    def _connect(self):
        return sqlite3.connect(self.db_path)

    def _initialize_schema(self):
        try:
            with self._lock:
                with self._connect() as conn:
                    current_version = self._get_user_version(conn)

                    if current_version == 0:
                        self._initialize_v1_schema(conn)
                        current_version = self._get_user_version(conn)

                    if current_version > self.CURRENT_SCHEMA_VERSION:
                        raise PersistenceError(
                            f"Database schema version {current_version} is newer than supported "
                            f"version {self.CURRENT_SCHEMA_VERSION}"
                        )

                    self._run_migrations(conn, current_version, self.CURRENT_SCHEMA_VERSION)
                    self._validate_schema(conn, self.CURRENT_SCHEMA_VERSION)
        except PersistenceError:
            raise
        except sqlite3.Error as e:
            self.logger.exception("SQLite schema initialization failed")
            raise PersistenceError("schema_initialization_failed") from e

    def _get_user_version(self, conn):
        row = conn.execute("PRAGMA user_version").fetchone()
        return int(row[0]) if row else 0

    def _set_user_version(self, conn, version):
        conn.execute(f"PRAGMA user_version = {int(version)}")
        conn.commit()

    def _initialize_v1_schema(self, conn):
        conn.execute(
            """
            CREATE TABLE playlist_entries (
                track_id TEXT PRIMARY KEY,
                artist_name TEXT NOT NULL,
                song_name TEXT NOT NULL,
                duration_ms INTEGER NOT NULL,
                track_uri TEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE history_entries (
                track_id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                genre TEXT NOT NULL,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE allowed_genres (
                genre TEXT PRIMARY KEY
            )
            """
        )
        self._set_user_version(conn, 1)

    def _run_migrations(self, conn, from_version, to_version):
        current = from_version
        while current < to_version:
            if current == 1:
                current = self._migrate_v1_to_v2(conn)
            elif current == 2:
                current = self._migrate_v2_to_v3(conn)
            else:
                raise PersistenceError(f"No migration path from schema version {current}")
        return current

    def _migrate_v1_to_v2(self, conn):
        conn.execute(
            """
            CREATE TABLE song_requests (
                request_id INTEGER PRIMARY KEY AUTOINCREMENT,
                track_id TEXT NOT NULL,
                artist_name TEXT NOT NULL,
                song_name TEXT NOT NULL,
                duration_ms INTEGER NOT NULL,
                track_uri TEXT NOT NULL,
                requested_by TEXT NOT NULL DEFAULT 'anonymous',
                genre TEXT NOT NULL DEFAULT 'Unknown',
                state TEXT NOT NULL,
                rejection_reason TEXT,
                requested_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                moderated_at DATETIME,
                moderated_by TEXT,
                playing_at DATETIME,
                played_at DATETIME
            )
            """
        )
        conn.execute("CREATE INDEX idx_song_requests_state_request_id ON song_requests(state, request_id)")

        conn.execute(
            """
            CREATE TABLE settings (
                setting_key TEXT PRIMARY KEY,
                setting_value TEXT NOT NULL
            )
            """
        )

        conn.execute(
            """
            INSERT INTO song_requests (
                track_id, artist_name, song_name, duration_ms, track_uri, requested_by, genre, state, requested_at
            )
            SELECT
                p.track_id,
                p.artist_name,
                p.song_name,
                p.duration_ms,
                p.track_uri,
                COALESCE(h.username, 'legacy'),
                COALESCE(h.genre, 'Unknown'),
                'approved',
                p.created_at
            FROM playlist_entries p
            LEFT JOIN history_entries h ON p.track_id = h.track_id
            ORDER BY p.rowid ASC
            """
        )

        allowed_genres = [row[0] for row in conn.execute("SELECT genre FROM allowed_genres ORDER BY genre ASC").fetchall()]
        self._set_setting(conn, "allowed_genres", allowed_genres)
        self._set_setting(conn, "blocked_genres", [])
        self._set_setting(conn, "allowed_artists", [])
        self._set_setting(conn, "blocked_artists", [])
        self._set_setting(conn, "duplicate_prevention", True)
        self._set_setting(conn, "max_approved_queue_length", 50)
        self._set_setting(conn, "system_mode", "strict")
        self._set_setting(conn, "public_join_base_url", "")

        self._set_user_version(conn, 2)
        self.logger.info("Migrated SQLite schema v1->v2")
        return 2

    def _migrate_v2_to_v3(self, conn):
        conn.execute("ALTER TABLE song_requests ADD COLUMN guest_nickname TEXT")
        conn.execute("UPDATE song_requests SET guest_nickname = requested_by WHERE guest_nickname IS NULL")
        self._set_setting(conn, "guest_cooldown_minutes", 0)
        self._set_setting(conn, "max_active_requests_per_guest", 2)
        self._set_setting(conn, "public_join_base_url", "")
        self._set_user_version(conn, 3)
        self.logger.info("Migrated SQLite schema v2->v3")
        return 3

    def _validate_schema(self, conn, expected_version):
        current_version = self._get_user_version(conn)
        if current_version != expected_version:
            raise PersistenceError(
                f"Schema version mismatch: expected {expected_version}, found {current_version}"
            )

        self._require_table_columns(
            conn,
            "song_requests",
            {
                "request_id", "track_id", "artist_name", "song_name", "duration_ms", "track_uri",
                "requested_by", "guest_nickname", "genre", "state", "rejection_reason", "requested_at",
                "moderated_at", "moderated_by", "playing_at", "played_at"
            }
        )
        self._require_table_columns(conn, "settings", {"setting_key", "setting_value"})

    def _require_table_columns(self, conn, table_name, required_columns):
        table_row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,)
        ).fetchone()
        if table_row is None:
            raise PersistenceError(f"Missing required table: {table_name}")

        rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
        existing_columns = {row[1] for row in rows}
        missing_columns = required_columns - existing_columns
        if missing_columns:
            raise PersistenceError(
                f"Table {table_name} missing required columns: {sorted(missing_columns)}"
            )

    def _set_setting(self, conn, key, value):
        conn.execute(
            """
            INSERT INTO settings(setting_key, setting_value) VALUES(?, ?)
            ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value
            """,
            (key, json.dumps(value))
        )

    def get_rules(self):
        defaults = {
            "allowed_artists": [],
            "blocked_artists": [],
            "allowed_genres": [],
            "blocked_genres": [],
            "duplicate_prevention": True,
            "max_approved_queue_length": 50,
            "guest_cooldown_minutes": 0,
            "max_active_requests_per_guest": 2,
        }
        with self._lock:
            with self._connect() as conn:
                settings = dict(conn.execute("SELECT setting_key, setting_value FROM settings").fetchall())

        rules = {}
        for key, default in defaults.items():
            value = settings.get(key)
            rules[key] = json.loads(value) if value is not None else default
        return rules

    def replace_rules(self, rules):
        validated = {
            "allowed_artists": [str(x).strip() for x in rules.get("allowed_artists", []) if str(x).strip()],
            "blocked_artists": [str(x).strip() for x in rules.get("blocked_artists", []) if str(x).strip()],
            "allowed_genres": [str(x).strip() for x in rules.get("allowed_genres", []) if str(x).strip()],
            "blocked_genres": [str(x).strip() for x in rules.get("blocked_genres", []) if str(x).strip()],
            "duplicate_prevention": bool(rules.get("duplicate_prevention", True)),
            "max_approved_queue_length": max(1, int(rules.get("max_approved_queue_length", 50))),
            "guest_cooldown_minutes": max(0, int(rules.get("guest_cooldown_minutes", 0))),
            "max_active_requests_per_guest": max(1, int(rules.get("max_active_requests_per_guest", 2))),
        }
        try:
            with self._lock:
                with self._connect() as conn:
                    for key, value in validated.items():
                        self._set_setting(conn, key, value)
                    conn.commit()
        except sqlite3.Error as e:
            self.logger.exception("Failed to persist rules")
            raise PersistenceError("rules_persist_failed") from e

    def get_system_mode(self):
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT setting_value FROM settings WHERE setting_key='system_mode'"
                ).fetchone()
        if not row:
            return "strict"
        mode = json.loads(row[0])
        return mode if mode in {"strict", "party"} else "strict"

    def set_system_mode(self, mode):
        if mode not in {"strict", "party"}:
            raise PersistenceError("invalid_system_mode")
        try:
            with self._lock:
                with self._connect() as conn:
                    self._set_setting(conn, "system_mode", mode)
                    conn.commit()
        except sqlite3.Error as e:
            self.logger.exception("Failed to persist system mode")
            raise PersistenceError("settings_persist_failed") from e


    def get_public_join_base_url(self):
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT setting_value FROM settings WHERE setting_key='public_join_base_url'"
                ).fetchone()
        if not row:
            return None
        value = json.loads(row[0])
        return value if isinstance(value, str) and value.strip() else None

    def set_public_join_base_url(self, base_url):
        normalized = (base_url or "").strip()
        try:
            with self._lock:
                with self._connect() as conn:
                    self._set_setting(conn, "public_join_base_url", normalized)
                    conn.commit()
        except sqlite3.Error as e:
            self.logger.exception("Failed to persist public join base URL")
            raise PersistenceError("settings_persist_failed") from e

    def create_request(
        self,
        track,
        user,
        genre,
        state,
        rejection_reason=None,
        moderated_by=None,
        guest_nickname=None,
    ):
        if state not in self.REQUEST_STATES:
            raise PersistenceError("invalid_request_state")
        guest_nickname = (guest_nickname or user or "anonymous").strip() or "anonymous"
        try:
            with self._lock:
                with self._connect() as conn:
                    cur = conn.execute(
                        """
                        INSERT INTO song_requests(
                            track_id, artist_name, song_name, duration_ms, track_uri,
                            requested_by, guest_nickname, genre, state, rejection_reason, moderated_at, moderated_by
                        )
                        VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                            CASE WHEN ? IS NOT NULL THEN CURRENT_TIMESTAMP ELSE NULL END,
                            ?)
                        """,
                        (
                            track["id"],
                            track["artists"][0]["name"],
                            track["name"],
                            int(track["duration_ms"]),
                            track["uri"],
                            user,
                            guest_nickname,
                            genre,
                            state,
                            rejection_reason,
                            moderated_by,
                            moderated_by,
                        )
                    )
                    conn.commit()
                    return cur.lastrowid
        except sqlite3.Error as e:
            self.logger.exception("Failed to create request")
            raise PersistenceError("request_persist_failed") from e

    def get_requests(self, states=None):
        query = (
            "SELECT request_id, track_id, artist_name, song_name, duration_ms, track_uri, "
            "requested_by, guest_nickname, genre, state, rejection_reason, requested_at, "
            "moderated_at, moderated_by, playing_at, played_at FROM song_requests"
        )
        params = []
        if states:
            placeholders = ",".join(["?"] * len(states))
            query += f" WHERE state IN ({placeholders})"
            params.extend(states)
        query += " ORDER BY request_id ASC"

        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(query, params).fetchall()

        return [self._row_to_request(row) for row in rows]

    def get_request_by_id(self, request_id):
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    """
                    SELECT request_id, track_id, artist_name, song_name, duration_ms, track_uri,
                           requested_by, guest_nickname, genre, state, rejection_reason, requested_at,
                           moderated_at, moderated_by, playing_at, played_at
                    FROM song_requests WHERE request_id=?
                    """,
                    (request_id,)
                ).fetchone()
        return self._row_to_request(row) if row else None

    def set_request_state(self, request_id, state, actor=None, rejection_reason=None):
        if state not in self.REQUEST_STATES:
            raise PersistenceError("invalid_request_state")
        updates = ["state=?"]
        params = [state]

        if state == "rejected":
            updates += ["rejection_reason=?", "moderated_at=CURRENT_TIMESTAMP", "moderated_by=?"]
            params += [rejection_reason or "rejected_by_admin", actor or "system"]
        elif state == "approved":
            updates += ["rejection_reason=NULL", "moderated_at=CURRENT_TIMESTAMP", "moderated_by=?"]
            params += [actor or "system"]
        elif state == "playing":
            updates += ["playing_at=CURRENT_TIMESTAMP"]
        elif state == "played":
            updates += ["played_at=CURRENT_TIMESTAMP"]

        params.append(request_id)

        try:
            with self._lock:
                with self._connect() as conn:
                    cur = conn.execute(f"UPDATE song_requests SET {', '.join(updates)} WHERE request_id=?", params)
                    conn.commit()
                    return cur.rowcount > 0
        except sqlite3.Error as e:
            self.logger.exception("Failed to update request state")
            raise PersistenceError("request_state_persist_failed") from e

    def get_current_playing_request(self):
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    """
                    SELECT request_id, track_id, artist_name, song_name, duration_ms, track_uri,
                           requested_by, guest_nickname, genre, state, rejection_reason, requested_at,
                           moderated_at, moderated_by, playing_at, played_at
                    FROM song_requests WHERE state='playing' ORDER BY playing_at DESC, request_id DESC LIMIT 1
                    """
                ).fetchone()
        return self._row_to_request(row) if row else None

    def get_oldest_approved_request(self):
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    """
                    SELECT request_id, track_id, artist_name, song_name, duration_ms, track_uri,
                           requested_by, guest_nickname, genre, state, rejection_reason, requested_at,
                           moderated_at, moderated_by, playing_at, played_at
                    FROM song_requests WHERE state='approved' ORDER BY request_id ASC LIMIT 1
                    """
                ).fetchone()
        return self._row_to_request(row) if row else None

    def load_history(self):
        requests = self.get_requests(states=["played", "playing", "approved", "pending", "rejected"])
        return {
            req["track_id"]: {"user": req["requested_by"], "guest_nickname": req["guest_nickname"], "genre": req["genre"]}
            for req in requests
        }

    def _row_to_request(self, row):
        if not row:
            return None
        return {
            "request_id": row[0],
            "track_id": row[1],
            "artist_name": row[2],
            "song_name": row[3],
            "duration_ms": row[4],
            "track_uri": row[5],
            "requested_by": row[6],
            "guest_nickname": row[7] or row[6],
            "genre": row[8],
            "state": row[9],
            "rejection_reason": row[10],
            "requested_at": row[11],
            "moderated_at": row[12],
            "moderated_by": row[13],
            "playing_at": row[14],
            "played_at": row[15],
        }
