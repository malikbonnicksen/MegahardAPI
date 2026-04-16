from conftest import import_fresh, install_external_stubs


install_external_stubs()
app = import_fresh("MegahardAPI")


class FakeStore:
    def __init__(self):
        self.requests = []
        self.rules = {
            "allowed_artists": [],
            "blocked_artists": [],
            "allowed_genres": [],
            "blocked_genres": [],
            "duplicate_prevention": True,
            "max_approved_queue_length": 50,
        }
        self.mode = "strict"
        self.last_id = 0

    def get_rules(self):
        return self.rules

    def get_system_mode(self):
        return self.mode

    def create_request(self, track, user, genre, state, rejection_reason=None, moderated_by=None, guest_nickname=None):
        self.last_id += 1
        self.requests.append({
            "request_id": self.last_id,
            "track_id": track["id"],
            "state": state,
            "track_uri": track["uri"],
            "requested_by": user,
            "guest_nickname": guest_nickname or user,
            "requested_at": "2026-01-01 00:00:00",
        })
        return self.last_id

    def get_requests(self, states=None):
        if not states:
            return list(self.requests)
        return [r for r in self.requests if r["state"] in states]

    def get_current_playing_request(self):
        for r in self.requests:
            if r["state"] == "playing":
                return r
        return None

    def get_oldest_approved_request(self):
        for r in self.requests:
            if r["state"] == "approved":
                return r
        return None

    def set_request_state(self, request_id, state, actor=None, rejection_reason=None):
        for r in self.requests:
            if r["request_id"] == request_id:
                r["state"] = state
                return True
        return False

    def get_request_by_id(self, request_id):
        for r in self.requests:
            if r["request_id"] == request_id:
                return r
        return None

    def load_history(self):
        return {}


class FakeSpotifyService:
    def __init__(self, track=None):
        self.track = track
        self.play_calls = 0

    def search_track(self, song):
        return self.track

    def get_track_genre(self, track):
        return "pop"

    def play_track_now(self, uri):
        self.play_calls += 1

    def get_currently_playing_track_id(self):
        return None


def _track(track_id="track-1"):
    return {
        "id": track_id,
        "name": "Song 1",
        "duration_ms": 1000,
        "uri": f"spotify:track:{track_id}",
        "artists": [{"name": "Artist 1", "id": "artist-1"}],
    }


def test_admin_login_valid_credentials_sets_session():
    dashboard = app.AdminDashboard(service=None, credential_store=type("CredStore", (), {
        "verify_username": staticmethod(lambda username: username == "admin"),
        "verify_password": staticmethod(lambda password: password == "pw"),
    })())
    app.cherrypy.request.json = {"username": "admin", "password": "pw"}
    app.cherrypy.session.clear()

    payload = dashboard.login()
    assert payload["success"] is True
    assert app.cherrypy.session.get("logged_in") is True


def test_strict_mode_submits_pending():
    service = app.ModeratedJukeboxService(FakeSpotifyService(_track()), FakeStore(), app.RuleEngine())
    result = service.submit_request("Artist - Song", "alice")

    assert result["success"] is True
    assert result["request"]["state"] == "pending"


def test_party_mode_auto_approves_and_starts_playback():
    store = FakeStore()
    store.mode = "party"
    spotify = FakeSpotifyService(_track())
    service = app.ModeratedJukeboxService(spotify, store, app.RuleEngine())

    result = service.submit_request("Artist - Song", "alice")

    assert result["success"] is True
    assert result["request"]["state"] == "approved"
    assert spotify.play_calls == 1


def test_duplicate_rule_rejects_second_active_request():
    store = FakeStore()
    spotify = FakeSpotifyService(_track())
    service = app.ModeratedJukeboxService(spotify, store, app.RuleEngine())

    first = service.submit_request("Artist - Song", "alice")
    second = service.submit_request("Artist - Song", "bob")

    assert first["success"] is True
    assert second["success"] is False
    assert second["error"] == "request_rejected_by_rule"
