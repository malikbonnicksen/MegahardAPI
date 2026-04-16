import socket
import logging
import hmac
import cherrypy
from cryptography.fernet import Fernet
import os
import bcrypt
from persistence import SQLiteStateStore, PersistenceError
from spotify_service import SpotifyService, SpotifyServiceError


def json_success(status=200, **data):
    cherrypy.response.status = status
    payload = {"success": True}
    payload.update(data)
    return payload


def json_error(error_code, status=400, message=None):
    cherrypy.response.status = status
    payload = {"success": False, "error": error_code}
    if message is not None:
        payload["message"] = message
    return payload


def json_not_ready(checks, message="Service is not ready"):
    cherrypy.response.status = 503
    return {
        "success": False,
        "ready": False,
        "error": "not_ready",
        "message": message,
        "checks": checks
    }


# Credential Manager (unchanged from earlier updates)
# Credential Manager (opdateret: tjekker først env-vars, så krypteret fil, ellers prompt)
class CredentialManager:
    def __init__(self, credential_file='credentials.enc', key_file='key.key'):
        self.credential_file = credential_file
        self.key_file = key_file

    def get_credentials(self):
        logger = logging.getLogger("megahard.config")
        # 1) Tjek miljøvariabler først (praktisk til servers/containers)
        client_id = os.environ.get("SPOTIFY_CLIENT_ID")
        client_secret = os.environ.get("SPOTIFY_CLIENT_SECRET")
        if client_id and client_secret:
            logger.info("Spotify credentials source=env")
            return client_id, client_secret

        # 2) Hvis ikke env-vars, prøv de krypterede filer
        if os.path.exists(self.credential_file) and os.path.exists(self.key_file):
            logger.info("Spotify credentials source=encrypted_files path=%s/%s", self.credential_file, self.key_file)
            return self._load_credentials()

        logger.error("Spotify credentials missing: expected env vars or encrypted files")
        raise RuntimeError(
            "Missing Spotify credentials. Set SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET "
            "or provide encrypted credentials files."
        )

    def _load_credentials(self):
        with open(self.key_file, 'rb') as key_file:
            key = key_file.read()
        cipher = Fernet(key)
        with open(self.credential_file, 'rb') as cred_file:
            encrypted_credentials = cred_file.read()
        decrypted_credentials = cipher.decrypt(encrypted_credentials).decode().split("\n")
        return decrypted_credentials[0], decrypted_credentials[1]


# Spotify Player
class SpotifyPlayer:
    def __init__(self, spotify_service, state_store):
        self.spotify_service = spotify_service
        self.state_store = state_store
        self.logger = logging.getLogger("megahard.spotify")
        self.playlist = self.state_store.load_playlist()
        self.now_playing = None
        self.started = False
        self.allowed_genres = set(self.state_store.load_allowed_genres())
        self.user_history = self.state_store.load_history()

    def add_to_playlist(self, song, user):
        if "-" not in song:
            return {
                "success": False,
                "error": "invalid_song_format",
                "status": 400,
                "message": "Format must be: Artist - Songname"
            }
        try:
            track = self.spotify_service.search_track(song)
        except SpotifyServiceError as e:
            return {"success": False, "error": e.error_code, "status": e.status}
        if not track:
            return {"success": False, "error": "song_not_found", "status": 404}
        genre = self.spotify_service.get_track_genre(track)
        if self.allowed_genres and genre not in self.allowed_genres:
            return {"success": False, "error": "genre_not_allowed", "status": 400}
        if any(item['id'] == track['id'] for item in self.playlist):
            return {"success": False, "error": "song_already_in_playlist", "status": 409}

        if not self.started:
            try:
                self.spotify_service.play_track_now(track['uri'])
                self.now_playing = track
                self.started = True
            except SpotifyServiceError as e:
                return {"success": False, "error": e.error_code, "status": e.status}
        else:
            try:
                self.spotify_service.queue_track(track['uri'])
            except SpotifyServiceError as e:
                return {"success": False, "error": e.error_code, "status": e.status}

        try:
            self.state_store.add_playlist_entry(track)
            self.state_store.upsert_history_entry(track['id'], user, genre)
        except PersistenceError:
            self.logger.exception("Failed to persist playlist/history mutation after Spotify accepted the track")
            return {"success": False, "error": "state_persist_failed", "status": 500}

        # Add to internal playlist + history after successful playback + persistence
        self.playlist.append(track)
        self.user_history[track['id']] = {"user": user, "genre": genre}

        return {
            "success": True,
            "message": f"{track['name']} by {track['artists'][0]['name']} added to playlist."
        }

    def set_allowed_genres(self, genres):
        self.state_store.replace_allowed_genres(genres)
        self.allowed_genres = set(genres)

    def get_user_history(self):
        return self.user_history

    def get_playlist(self):
        return [
            {"Artist": t['artists'][0]['name'], "Song": t['name'], "Duration": t['duration_ms'], "id": t['id']}
            for t in self.playlist
        ]

    def search_tracks(self, query):
        try:
            track = self.spotify_service.search_track(query)
        except SpotifyServiceError as e:
            return {"success": False, "error": e.error_code, "status": e.status}

        if not track:
            return {"success": True, "results": []}

        genre = self.spotify_service.get_track_genre(track)
        return {
            "success": True,
            "results": [{
                "id": track["id"],
                "artist": track["artists"][0]["name"],
                "song": track["name"],
                "duration_ms": track["duration_ms"],
                "genre": genre,
            }]
        }

# Admin Dashboard
# Admin Dashboard (opdateret: hent admin-creds fra env-vars hvis tilgængeligt)
class AdminCredentialStore:
    def __init__(self):
        self.logger = logging.getLogger("megahard.config")
        self.username, self.password_hash = self._load_credentials_from_env()

    def _load_credentials_from_env(self):
        username = os.environ.get("ADMIN_USERNAME")
        password_hash = os.environ.get("ADMIN_PASSWORD_HASH")
        password_plain = os.environ.get("ADMIN_PASSWORD")

        if not username:
            self.logger.error("Admin credentials missing: ADMIN_USERNAME")
            raise RuntimeError("Missing required env var: ADMIN_USERNAME")

        if not password_hash and not password_plain:
            self.logger.error("Admin credentials missing: ADMIN_PASSWORD_HASH or ADMIN_PASSWORD")
            raise RuntimeError("Missing required env var: ADMIN_PASSWORD_HASH or ADMIN_PASSWORD")

        if not password_hash and password_plain:
            password_hash = bcrypt.hashpw(password_plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
            password_plain = None

        try:
            # valider at hash-formatet er brugbart for bcrypt
            bcrypt.checkpw(b"validation-probe", password_hash.encode("utf-8"))
        except ValueError as e:
            self.logger.error("Admin credentials invalid: ADMIN_PASSWORD_HASH format error")
            raise RuntimeError("ADMIN_PASSWORD_HASH is not a valid bcrypt hash") from e

        self.logger.info("Admin auth configuration loaded for username=%s", username)
        return username, password_hash

    def verify_username(self, provided_username):
        if not isinstance(provided_username, str):
            return False
        return hmac.compare_digest(self.username, provided_username)

    def verify_password(self, provided_password):
        if not isinstance(provided_password, str):
            return False
        try:
            return bcrypt.checkpw(provided_password.encode("utf-8"), self.password_hash.encode("utf-8"))
        except ValueError:
            return False


class AdminDashboard:
    def __init__(self, player, credential_store):
        self.player = player
        self.credential_store = credential_store
        self.logger = logging.getLogger("megahard.auth")

    @cherrypy.expose
    def index(self):
        with open("admin.html", "r") as f:
            return f.read()

    @cherrypy.expose
    @cherrypy.tools.json_in()
    @cherrypy.tools.json_out()
    def login(self):
        try:
            input_data = cherrypy.request.json
            username = input_data.get("username")
            password = input_data.get("password")
        except Exception:
            return json_error("invalid_request_body", status=400)

        is_valid = self.credential_store.verify_username(username) and self.credential_store.verify_password(password)

        if is_valid:
            cherrypy.session.regenerate()
            cherrypy.session['logged_in'] = True
            self.logger.info("Admin login succeeded for username='%s'", username)
            return json_success()

        self.logger.warning("Admin login failed for username='%s'", username)
        return json_error("invalid_credentials", status=401)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def logout(self):
        cherrypy.session.clear()
        cherrypy.lib.sessions.expire()
        return json_success(message="Logged out successfully.")

    def _require_login(self):
        if not cherrypy.session.get('logged_in'):
            return False
        return True

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def GET(self):
        if not self._require_login():
            return json_error("unauthorized", status=401)
        try:
            return json_success(
                playlist=self.player.get_playlist(),
                user_history=self.player.get_user_history(),
                allowed_genres=list(self.player.allowed_genres)
            )
        except Exception:
            self.logger.exception("Admin dashboard GET failed")
            return json_error("internal_server_error", status=500)


    @cherrypy.expose
    @cherrypy.tools.json_in()
    @cherrypy.tools.json_out()
    def POST(self):
        if not self._require_login():
            return json_error("unauthorized", status=401)
        try:
            input_data = cherrypy.request.json
            genres = input_data.get('genres', [])
            if not isinstance(genres, list):
                return json_error("invalid_genres_payload", status=400)
            self.player.set_allowed_genres(genres)
            return json_success(message=f"Allowed genres updated: {genres}")
        except PersistenceError:
            self.logger.exception("Persisting allowed genres failed")
            return json_error("state_persist_failed", status=500)
        except Exception:
            self.logger.exception("Admin dashboard POST failed")
            return json_error("internal_server_error", status=500)


# App-facing API routes
class QueueAPI:
    def __init__(self, player):
        self.player = player
        self.logger = logging.getLogger("megahard.api")

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def GET(self):
        try:
            playlist = self.player.get_playlist()
            return json_success(playlist=playlist)
        except Exception:
            self.logger.exception("Playlist GET failed")
            return json_error("internal_server_error", status=500)

    @cherrypy.expose
    @cherrypy.tools.json_in()
    @cherrypy.tools.json_out()
    def POST(self):
        try:
            input_data = cherrypy.request.json
            song = input_data.get('song')
            user = input_data.get('user', 'anonymous')
            if not isinstance(song, str) or not song.strip():
                return json_error("song_required", status=400)
            if not isinstance(user, str):
                user = "anonymous"
            self.logger.info("queue_add_attempt user=%s", user)
            result = self.player.add_to_playlist(song, user)
            if not result.get("success"):
                self.logger.warning("queue_add_failed user=%s error=%s", user, result.get("error", "request_failed"))
                return json_error(
                    result.get("error", "request_failed"),
                    status=result.get("status", 400),
                    message=result.get("message")
                )
            self.logger.info("queue_add_success user=%s", user)
            return json_success(message=result.get("message"))
        except Exception:
            self.logger.exception("Playlist PUT failed")
            return json_error("internal_server_error", status=500)


class HistoryAPI:
    def __init__(self, player):
        self.player = player
        self.logger = logging.getLogger("megahard.api")

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def GET(self):
        try:
            return json_success(history=self.player.get_user_history())
        except Exception:
            self.logger.exception("History GET failed")
            return json_error("internal_server_error", status=500)


class SearchAPI:
    def __init__(self, player):
        self.player = player
        self.logger = logging.getLogger("megahard.api")

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def GET(self, q=None):
        if not isinstance(q, str) or not q.strip():
            return json_error("query_required", status=400)
        try:
            result = self.player.search_tracks(q.strip())
            if not result.get("success"):
                return json_error(result.get("error", "request_failed"), status=result.get("status", 400))
            return json_success(results=result.get("results", []))
        except Exception:
            self.logger.exception("Search GET failed")
            return json_error("internal_server_error", status=500)


class HealthAPI:
    def __init__(self, player):
        self.player = player

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def GET(self):
        return json_success(service_status="ok")


class ReadinessAPI:
    def __init__(self, checks):
        self.checks = checks

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def GET(self):
        ready = all(self.checks.values())
        if not ready:
            return json_not_ready(checks=self.checks)
        return json_success(ready=True, checks=self.checks)


# Legacy root API kept as compatibility shim for older clients.
class MegahardAPI:
    def __init__(self, queue_api):
        self.queue_api = queue_api

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def GET(self):
        return self.queue_api.GET()

    @cherrypy.expose
    @cherrypy.tools.json_in()
    @cherrypy.tools.json_out()
    def PUT(self):
        return self.queue_api.POST()


if __name__ == '__main__':
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    startup_logger = logging.getLogger("megahard.startup")
    db_path = os.environ.get("MEGAHARD_DB_PATH", "megahard_state.db")
    try:
        state_store = SQLiteStateStore(db_path)
    except PersistenceError as e:
        startup_logger.error("Startup failed: persistence initialization error db_path=%s", db_path)
        raise RuntimeError(f"Failed to initialize SQLite state store at '{db_path}'") from e

    host_override = os.environ.get("MEGAHARD_HOST")
    port_override = os.environ.get("MEGAHARD_PORT")
    if host_override:
        ipaddr = host_override
    else:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ipaddr = s.getsockname()[0]
        s.close()
    portnr = int(port_override) if port_override else 6666

    cherrypy.config.update({
        'server.socket_host': ipaddr,
        'server.socket_port': portnr,
        'tools.sessions.on': True,
        'tools.sessions.timeout': 30,
        'tools.sessions.storage_type': 'ram'  # kan ændres til 'file' hvis ønsket
    })

    credential_manager = CredentialManager()
    try:
        spotify_service = SpotifyService(credential_manager)
    except SpotifyServiceError as e:
        startup_logger.error("Startup failed: Spotify service initialization error code=%s", e.error_code)
        raise RuntimeError(f"Failed to initialize Spotify service ({e.error_code})") from e
    shared_player = SpotifyPlayer(spotify_service, state_store)
    queue_api = QueueAPI(shared_player)

    admin_credentials = AdminCredentialStore()
    readiness_checks = {
        "persistence": True,
        "spotify": True,
        "admin_auth": True
    }

    cherrypy.tree.mount(MegahardAPI(queue_api), '/')
    cherrypy.tree.mount(queue_api, '/queue')
    cherrypy.tree.mount(HistoryAPI(shared_player), '/history')
    cherrypy.tree.mount(SearchAPI(shared_player), '/search')
    cherrypy.tree.mount(HealthAPI(shared_player), '/health')
    cherrypy.tree.mount(ReadinessAPI(readiness_checks), '/ready')
    cherrypy.tree.mount(AdminDashboard(shared_player, admin_credentials), '/admin')
    startup_logger.info(
        "Startup complete host=%s port=%s db_path=%s spotify_initialized=%s admin_auth_initialized=%s",
        ipaddr,
        portnr,
        db_path,
        True,
        True
    )
    cherrypy.engine.start()
    cherrypy.engine.block()
