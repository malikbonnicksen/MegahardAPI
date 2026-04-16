import hmac
import logging
import os
import socket

import bcrypt
import cherrypy
from cryptography.fernet import Fernet

from persistence import PersistenceError, SQLiteStateStore
from rule_engine import RuleEngine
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
        "checks": checks,
    }




def infer_request_base_url(default_scheme="http"):
    headers = getattr(cherrypy.request, "headers", {}) or {}
    host = headers.get("Host")
    if not host:
        return None
    scheme = headers.get("X-Forwarded-Proto", default_scheme)
    return f"{scheme}://{host}"

class CredentialManager:
    def __init__(self, credential_file="credentials.enc", key_file="key.key"):
        self.credential_file = credential_file
        self.key_file = key_file

    def get_credentials(self):
        logger = logging.getLogger("megahard.config")
        client_id = os.environ.get("SPOTIFY_CLIENT_ID")
        client_secret = os.environ.get("SPOTIFY_CLIENT_SECRET")
        if client_id and client_secret:
            logger.info("Spotify credentials source=env")
            return client_id, client_secret

        if os.path.exists(self.credential_file) and os.path.exists(self.key_file):
            logger.info("Spotify credentials source=encrypted_files path=%s/%s", self.credential_file, self.key_file)
            return self._load_credentials()

        logger.error("Spotify credentials missing: expected env vars or encrypted files")
        raise RuntimeError(
            "Missing Spotify credentials. Set SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET "
            "or provide encrypted credentials files."
        )

    def _load_credentials(self):
        with open(self.key_file, "rb") as key_file:
            key = key_file.read()
        cipher = Fernet(key)
        with open(self.credential_file, "rb") as cred_file:
            encrypted_credentials = cred_file.read()
        decrypted_credentials = cipher.decrypt(encrypted_credentials).decode().split("\n")
        return decrypted_credentials[0], decrypted_credentials[1]


class ModeratedJukeboxService:
    def __init__(self, spotify_service, state_store, rule_engine):
        self.spotify_service = spotify_service
        self.state_store = state_store
        self.rule_engine = rule_engine
        self.logger = logging.getLogger("megahard.jukebox")

    def _track_to_request_payload(self, track, user, genre, state, request_id, guest_nickname, rejection_reason=None):
        return {
            "request_id": request_id,
            "track_id": track["id"],
            "artist_name": track["artists"][0]["name"],
            "song_name": track["name"],
            "duration_ms": int(track["duration_ms"]),
            "track_uri": track["uri"],
            "requested_by": user,
            "guest_nickname": guest_nickname,
            "genre": genre,
            "state": state,
            "rejection_reason": rejection_reason,
        }

    def submit_request(self, song, user, guest_nickname=None):
        if "-" not in song:
            return {
                "success": False,
                "error": "invalid_song_format",
                "status": 400,
                "message": "Format must be: Artist - Songname",
            }

        try:
            track = self.spotify_service.search_track(song)
        except SpotifyServiceError as e:
            return {"success": False, "error": e.error_code, "status": e.status}

        if not track:
            return {"success": False, "error": "song_not_found", "status": 404}

        guest_nickname = (guest_nickname or user or "anonymous").strip() or "anonymous"
        genre = self.spotify_service.get_track_genre(track)
        rules = self.state_store.get_rules()
        mode = self.state_store.get_system_mode()
        all_requests_snapshot = self.state_store.get_requests()

        evaluation = self.rule_engine.evaluate_submission(track, genre, rules, all_requests_snapshot, guest_nickname)

        if not evaluation.allowed:
            request_id = self.state_store.create_request(
                track,
                user,
                genre,
                state="rejected",
                rejection_reason=evaluation.reason,
                moderated_by="system",
                guest_nickname=guest_nickname,
            )
            return {
                "success": False,
                "error": "request_rejected_by_rule",
                "status": 400,
                "reason": evaluation.reason,
                "message": evaluation.message,
                "request": self._track_to_request_payload(
                    track, user, genre, "rejected", request_id, guest_nickname, rejection_reason=evaluation.reason
                ),
            }

        target_state = "approved" if mode == "party" else "pending"
        request_id = self.state_store.create_request(track, user, genre, state=target_state, guest_nickname=guest_nickname)

        if target_state == "approved":
            self._trigger_playback_for_approved_queue()

        return {
            "success": True,
            "request": self._track_to_request_payload(track, user, genre, target_state, request_id, guest_nickname),
        }

    def get_public_queue(self):
        requests = self.state_store.get_requests(states=["approved", "playing"])
        return [
            {
                "request_id": r["request_id"],
                "state": r["state"],
                "Artist": r["artist_name"],
                "Song": r["song_name"],
                "Duration": r["duration_ms"],
                "id": r["track_id"],
                "guest_nickname": r.get("guest_nickname"),
            }
            for r in requests
        ]

    def get_pending_requests(self):
        return self.state_store.get_requests(states=["pending"])

    def get_history(self):
        return self.state_store.load_history()

    def get_join_url(self, inferred_base_url=None):
        configured = self.state_store.get_public_join_base_url()
        join_base = configured or (inferred_base_url or "")
        if not join_base:
            return None
        return join_base.rstrip("/")


    def approve_request(self, request_id, actor):
        request = self.state_store.get_request_by_id(request_id)
        if not request:
            return False, "request_not_found"
        if request["state"] != "pending":
            return False, "request_not_pending"

        self.state_store.set_request_state(request_id, "approved", actor=actor)
        self._trigger_playback_for_approved_queue()
        return True, None

    def reject_request(self, request_id, actor, reason="rejected_by_admin"):
        request = self.state_store.get_request_by_id(request_id)
        if not request:
            return False, "request_not_found"
        if request["state"] != "pending":
            return False, "request_not_pending"

        self.state_store.set_request_state(request_id, "rejected", actor=actor, rejection_reason=reason)
        return True, None

    def remove_approved_request(self, request_id, actor):
        request = self.state_store.get_request_by_id(request_id)
        if not request:
            return False, "request_not_found"
        if request["state"] != "approved":
            return False, "request_not_approved"
        self.state_store.set_request_state(request_id, "rejected", actor=actor, rejection_reason="removed_from_queue")
        return True, None

    def _trigger_playback_for_approved_queue(self):
        self.reconcile_playback_state()
        current_playing = self.state_store.get_current_playing_request()
        if current_playing:
            return
        next_approved = self.state_store.get_oldest_approved_request()
        if not next_approved:
            return
        try:
            self.spotify_service.play_track_now(next_approved["track_uri"])
        except SpotifyServiceError:
            self.logger.exception("Failed to start approved request playback")
            return
        self.state_store.set_request_state(next_approved["request_id"], "playing")

    def reconcile_playback_state(self):
        spotify_track_id = self.spotify_service.get_currently_playing_track_id()
        db_playing = self.state_store.get_current_playing_request()

        if db_playing and spotify_track_id == db_playing["track_id"]:
            return

        if db_playing and spotify_track_id != db_playing["track_id"]:
            self.state_store.set_request_state(db_playing["request_id"], "played")

        if spotify_track_id:
            approved = self.state_store.get_requests(states=["approved"])
            matching = next((r for r in approved if r["track_id"] == spotify_track_id), None)
            if matching:
                self.state_store.set_request_state(matching["request_id"], "playing")
                return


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

        try:
            bcrypt.checkpw(b"validation-probe", password_hash.encode("utf-8"))
        except ValueError as e:
            self.logger.error("Admin credentials invalid: ADMIN_PASSWORD_HASH format error")
            raise RuntimeError("ADMIN_PASSWORD_HASH is not a valid bcrypt hash") from e

        self.logger.info("Admin auth configuration loaded for username=%s", username)
        return username, password_hash

    def verify_username(self, provided_username):
        return isinstance(provided_username, str) and hmac.compare_digest(self.username, provided_username)

    def verify_password(self, provided_password):
        if not isinstance(provided_password, str):
            return False
        try:
            return bcrypt.checkpw(provided_password.encode("utf-8"), self.password_hash.encode("utf-8"))
        except ValueError:
            return False


class AdminDashboard:
    def __init__(self, service, credential_store):
        self.service = service
        self.credential_store = credential_store
        self.logger = logging.getLogger("megahard.auth")

    @cherrypy.expose
    def index(self):
        with open("admin.html", "r", encoding="utf-8") as f:
            return f.read()

    def _require_login(self):
        return bool(cherrypy.session.get("logged_in"))

    def _require_login_json(self):
        if not self._require_login():
            return json_error("unauthorized", status=401)
        return None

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
        if not is_valid:
            self.logger.warning("Admin login failed for username='%s'", username)
            return json_error("invalid_credentials", status=401)

        cherrypy.session.regenerate()
        cherrypy.session["logged_in"] = True
        cherrypy.session["admin_username"] = username
        return json_success()

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def logout(self):
        cherrypy.session.clear()
        cherrypy.lib.sessions.expire()
        return json_success(message="Logged out successfully.")

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def GET(self):
        unauthorized = self._require_login_json()
        if unauthorized:
            return unauthorized
        try:
            self.service.reconcile_playback_state()
            return json_success(
                pending=self.service.get_pending_requests(),
                queue=self.service.get_public_queue(),
                rules=self.service.state_store.get_rules(),
                system_mode=self.service.state_store.get_system_mode(),
                join_url=self.service.get_join_url(inferred_base_url=infer_request_base_url()),
                public_join_base_url=self.service.state_store.get_public_join_base_url() or "",
            )
        except Exception:
            self.logger.exception("Admin dashboard GET failed")
            return json_error("internal_server_error", status=500)


class QueueAPI:
    def __init__(self, service):
        self.service = service

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def GET(self):
        self.service.reconcile_playback_state()
        return json_success(playlist=self.service.get_public_queue())

    @cherrypy.expose
    @cherrypy.tools.json_in()
    @cherrypy.tools.json_out()
    def POST(self):
        input_data = cherrypy.request.json
        song = input_data.get("song")
        user = input_data.get("user", "anonymous")
        nickname = input_data.get("nickname")
        if not isinstance(song, str) or not song.strip():
            return json_error("song_required", status=400)
        if not isinstance(user, str) or not user.strip():
            user = "anonymous"
        if not isinstance(nickname, str) or not nickname.strip():
            nickname = user

        result = self.service.submit_request(song.strip(), user.strip(), guest_nickname=nickname.strip())
        if not result.get("success"):
            return json_error(
                result.get("error", "request_failed"),
                status=result.get("status", 400),
                message=result.get("message") or result.get("reason"),
            )
        return json_success(request=result["request"])


class RequestsAPI:
    def __init__(self, service):
        self.service = service
        self.logger = logging.getLogger("megahard.api")

    @cherrypy.expose
    @cherrypy.tools.json_in()
    @cherrypy.tools.json_out()
    def POST(self):
        return QueueAPI(self.service).POST()


class ModerationAPI:
    def __init__(self, service):
        self.service = service

    def _require_admin(self):
        if not cherrypy.session.get("logged_in"):
            return None, json_error("unauthorized", status=401)
        return cherrypy.session.get("admin_username", "admin"), None

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def pending(self):
        _, unauthorized = self._require_admin()
        if unauthorized:
            return unauthorized
        return json_success(requests=self.service.get_pending_requests())

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def approve(self, request_id=None):
        actor, unauthorized = self._require_admin()
        if unauthorized:
            return unauthorized
        if request_id is None:
            return json_error("request_id_required", status=400)
        ok, error = self.service.approve_request(int(request_id), actor)
        if not ok:
            return json_error(error, status=404 if error == "request_not_found" else 409)
        return json_success(message="request_approved")

    @cherrypy.expose
    @cherrypy.tools.json_in()
    @cherrypy.tools.json_out()
    def reject(self, request_id=None):
        actor, unauthorized = self._require_admin()
        if unauthorized:
            return unauthorized
        if request_id is None:
            return json_error("request_id_required", status=400)
        reason = (cherrypy.request.json or {}).get("reason", "rejected_by_admin")
        ok, error = self.service.reject_request(int(request_id), actor, reason=reason)
        if not ok:
            return json_error(error, status=404 if error == "request_not_found" else 409)
        return json_success(message="request_rejected")

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def remove(self, request_id=None):
        actor, unauthorized = self._require_admin()
        if unauthorized:
            return unauthorized
        if request_id is None:
            return json_error("request_id_required", status=400)
        ok, error = self.service.remove_approved_request(int(request_id), actor)
        if not ok:
            return json_error(error, status=404 if error == "request_not_found" else 409)
        return json_success(message="request_removed")


class ConfigAPI:
    def __init__(self, service):
        self.service = service

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def GET(self):
        inferred = infer_request_base_url()
        return json_success(
            system_mode=self.service.state_store.get_system_mode(),
            join_url=self.service.get_join_url(inferred_base_url=inferred),
        )


class AdminConfigAPI:
    def __init__(self, service):
        self.service = service

    def _require_admin(self):
        if not cherrypy.session.get("logged_in"):
            return json_error("unauthorized", status=401)
        return None

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def GET(self):
        unauthorized = self._require_admin()
        if unauthorized:
            return unauthorized
        return json_success(
            rules=self.service.state_store.get_rules(),
            system_mode=self.service.state_store.get_system_mode(),
            public_join_base_url=self.service.state_store.get_public_join_base_url() or "",
            join_url=self.service.get_join_url(inferred_base_url=infer_request_base_url()),
        )

    @cherrypy.expose
    @cherrypy.tools.json_in()
    @cherrypy.tools.json_out()
    def POST(self):
        unauthorized = self._require_admin()
        if unauthorized:
            return unauthorized
        payload = cherrypy.request.json or {}
        rules = payload.get("rules")
        mode = payload.get("system_mode")
        public_join_base_url = payload.get("public_join_base_url")

        try:
            if isinstance(rules, dict):
                self.service.state_store.replace_rules(rules)
            if mode is not None:
                self.service.state_store.set_system_mode(mode)
            if isinstance(public_join_base_url, str):
                self.service.state_store.set_public_join_base_url(public_join_base_url)
        except PersistenceError as e:
            return json_error(str(e), status=400)

        return json_success(
            rules=self.service.state_store.get_rules(),
            system_mode=self.service.state_store.get_system_mode(),
            public_join_base_url=self.service.state_store.get_public_join_base_url() or "",
            join_url=self.service.get_join_url(inferred_base_url=infer_request_base_url()),
        )


class HistoryAPI:
    def __init__(self, service):
        self.service = service

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def GET(self):
        return json_success(history=self.service.get_history())


class SearchAPI:
    def __init__(self, service):
        self.service = service

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def GET(self, q=None):
        if not isinstance(q, str) or not q.strip():
            return json_error("query_required", status=400)
        try:
            track = self.service.spotify_service.search_track(q.strip())
            if not track:
                return json_success(results=[])
            genre = self.service.spotify_service.get_track_genre(track)
            return json_success(
                results=[{
                    "id": track["id"],
                    "artist": track["artists"][0]["name"],
                    "song": track["name"],
                    "duration_ms": track["duration_ms"],
                    "genre": genre,
                }]
            )
        except SpotifyServiceError as e:
            return json_error(e.error_code, status=e.status)


class HealthAPI:
    def __init__(self, service):
        self.service = service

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


class MegahardAPI:
    def __init__(self, requests_api, queue_api):
        self.requests_api = requests_api
        self.queue_api = queue_api

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def GET(self):
        return self.queue_api.GET()

    @cherrypy.expose
    @cherrypy.tools.json_in()
    @cherrypy.tools.json_out()
    def PUT(self):
        return self.requests_api.POST()


if __name__ == "__main__":
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    startup_logger = logging.getLogger("megahard.startup")
    db_path = os.environ.get("MEGAHARD_DB_PATH", "megahard_state.db")

    state_store = SQLiteStateStore(db_path)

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

    cherrypy.config.update(
        {
            "server.socket_host": ipaddr,
            "server.socket_port": portnr,
            "tools.sessions.on": True,
            "tools.sessions.timeout": 30,
            "tools.sessions.storage_type": "ram",
        }
    )

    credential_manager = CredentialManager()
    spotify_service = SpotifyService(credential_manager)
    moderation_service = ModeratedJukeboxService(spotify_service, state_store, RuleEngine())
    queue_api = QueueAPI(moderation_service)
    requests_api = RequestsAPI(moderation_service)

    admin_credentials = AdminCredentialStore()
    readiness_checks = {"persistence": True, "spotify": True, "admin_auth": True}

    cherrypy.tree.mount(MegahardAPI(requests_api, queue_api), "/")
    cherrypy.tree.mount(queue_api, "/queue")
    cherrypy.tree.mount(requests_api, "/requests")
    cherrypy.tree.mount(HistoryAPI(moderation_service), "/history")
    cherrypy.tree.mount(SearchAPI(moderation_service), "/search")
    cherrypy.tree.mount(HealthAPI(moderation_service), "/health")
    cherrypy.tree.mount(ReadinessAPI(readiness_checks), "/ready")
    cherrypy.tree.mount(AdminDashboard(moderation_service, admin_credentials), "/admin")
    cherrypy.tree.mount(ModerationAPI(moderation_service), "/admin/requests")
    cherrypy.tree.mount(ConfigAPI(moderation_service), "/settings")
    cherrypy.tree.mount(AdminConfigAPI(moderation_service), "/admin/config")

    startup_logger.info("Startup complete host=%s port=%s db_path=%s", ipaddr, portnr, db_path)
    cherrypy.engine.start()
    cherrypy.engine.block()
