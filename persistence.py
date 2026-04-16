import logging
import sqlite3
import threading


class PersistenceError(Exception):
    pass


class SQLiteStateStore:
    CURRENT_SCHEMA_VERSION = 1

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
                    self.logger.info("SQLite schema version detected: %s", current_version)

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
        self.logger.info("Initialized SQLite schema v1")

    def _run_migrations(self, conn, from_version, to_version):
        current = from_version
        while current < to_version:
            if current == 1:
                current = self._migrate_v1_to_v2(conn)
            else:
                raise PersistenceError(f"No migration path from schema version {current}")
        return current

    def _migrate_v1_to_v2(self, conn):
        raise PersistenceError("Migration v1->v2 is not implemented yet")

    def _validate_schema(self, conn, expected_version):
        current_version = self._get_user_version(conn)
        if current_version != expected_version:
            raise PersistenceError(
                f"Schema version mismatch: expected {expected_version}, found {current_version}"
            )

        self._require_table_columns(
            conn,
            "playlist_entries",
            {"track_id", "artist_name", "song_name", "duration_ms", "track_uri", "created_at"}
        )
        self._require_table_columns(
            conn,
            "history_entries",
            {"track_id", "username", "genre", "updated_at"}
        )
        self._require_table_columns(conn, "allowed_genres", {"genre"})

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

    def load_playlist(self):
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT track_id, artist_name, song_name, duration_ms, track_uri
                    FROM playlist_entries
                    ORDER BY rowid ASC
                    """
                ).fetchall()

        return [
            {
                "id": row[0],
                "name": row[2],
                "duration_ms": row[3],
                "uri": row[4],
                "artists": [{"name": row[1], "id": None}]
            }
            for row in rows
        ]

    def load_history(self):
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT track_id, username, genre
                    FROM history_entries
                    """
                ).fetchall()

        return {track_id: {"user": username, "genre": genre} for track_id, username, genre in rows}

    def load_allowed_genres(self):
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT genre FROM allowed_genres ORDER BY genre ASC
                    """
                ).fetchall()
        return [row[0] for row in rows]

    def add_playlist_entry(self, track):
        try:
            with self._lock:
                with self._connect() as conn:
                    conn.execute(
                        """
                        INSERT INTO playlist_entries(track_id, artist_name, song_name, duration_ms, track_uri)
                        VALUES(?, ?, ?, ?, ?)
                        """,
                        (
                            track["id"],
                            track["artists"][0]["name"],
                            track["name"],
                            int(track["duration_ms"]),
                            track["uri"]
                        )
                    )
                    conn.commit()
        except sqlite3.IntegrityError as e:
            raise PersistenceError("playlist_entry_conflict") from e
        except sqlite3.Error as e:
            self.logger.exception("Failed to persist playlist entry")
            raise PersistenceError("playlist_persist_failed") from e

    def upsert_history_entry(self, track_id, user, genre):
        try:
            with self._lock:
                with self._connect() as conn:
                    conn.execute(
                        """
                        INSERT INTO history_entries(track_id, username, genre, updated_at)
                        VALUES(?, ?, ?, CURRENT_TIMESTAMP)
                        ON CONFLICT(track_id)
                        DO UPDATE SET username=excluded.username, genre=excluded.genre, updated_at=CURRENT_TIMESTAMP
                        """,
                        (track_id, user, genre)
                    )
                    conn.commit()
        except sqlite3.Error as e:
            self.logger.exception("Failed to persist history entry")
            raise PersistenceError("history_persist_failed") from e

    def replace_allowed_genres(self, genres):
        try:
            with self._lock:
                with self._connect() as conn:
                    conn.execute("DELETE FROM allowed_genres")
                    conn.executemany(
                        "INSERT INTO allowed_genres(genre) VALUES(?)",
                        [(genre,) for genre in genres]
                    )
                    conn.commit()
        except sqlite3.Error as e:
            self.logger.exception("Failed to persist allowed genres")
            raise PersistenceError("allowed_genres_persist_failed") from e
