from conftest import import_fresh, install_external_stubs


install_external_stubs()
app = import_fresh("MegahardAPI")


class FakeStore:
    def __init__(self):
        self.persisted_playlist = []
        self.persisted_history = {}
        self.allowed = []

    def load_playlist(self):
        return []

    def load_allowed_genres(self):
        return []

    def load_history(self):
        return {}

    def add_playlist_entry(self, track):
        self.persisted_playlist.append(track["id"])

    def upsert_history_entry(self, track_id, user, genre):
        self.persisted_history[track_id] = {"user": user, "genre": genre}

    def replace_allowed_genres(self, genres):
        self.allowed = list(genres)


class FakeSpotifyService:
    def __init__(self, track=None, fail_on_play=False):
        self.track = track
        self.fail_on_play = fail_on_play
        self.play_calls = 0
        self.queue_calls = 0

    def search_track(self, song):
        return self.track

    def get_track_genre(self, track):
        return "pop"

    def play_track_now(self, uri):
        self.play_calls += 1
        if self.fail_on_play:
            raise app.SpotifyServiceError("no_active_spotify_device", status=503)

    def queue_track(self, uri):
        self.queue_calls += 1
        if self.fail_on_play:
            raise app.SpotifyServiceError("spotify_request_failed", status=502)


def _test_track():
    return {
        "id": "track-1",
        "name": "Song 1",
        "duration_ms": 1000,
        "uri": "spotify:track:1",
        "artists": [{"name": "Artist 1", "id": "artist-1"}],
    }


def test_json_helpers_contract():
    app.cherrypy.response.status = 200
    ok_payload = app.json_success(message="ok")
    assert app.cherrypy.response.status == 200
    assert ok_payload == {"success": True, "message": "ok"}

    err_payload = app.json_error("invalid_credentials", status=401)
    assert app.cherrypy.response.status == 401
    assert err_payload == {"success": False, "error": "invalid_credentials"}


def test_admin_login_invalid_credentials_returns_structured_401():
    dashboard = app.AdminDashboard(player=None, credential_store=type("CredStore", (), {
        "verify_username": staticmethod(lambda username: False),
        "verify_password": staticmethod(lambda password: False),
    })())
    app.cherrypy.request.json = {"username": "bad", "password": "bad"}
    app.cherrypy.session.clear()

    payload = dashboard.login()
    assert payload == {"success": False, "error": "invalid_credentials"}
    assert app.cherrypy.response.status == 401


def test_admin_login_valid_credentials_sets_session():
    dashboard = app.AdminDashboard(player=None, credential_store=type("CredStore", (), {
        "verify_username": staticmethod(lambda username: username == "admin"),
        "verify_password": staticmethod(lambda password: password == "pw"),
    })())
    app.cherrypy.request.json = {"username": "admin", "password": "pw"}
    app.cherrypy.session.clear()

    payload = dashboard.login()
    assert payload["success"] is True
    assert app.cherrypy.session.get("logged_in") is True


def test_track_not_found_path():
    player = app.SpotifyPlayer(FakeSpotifyService(track=None), FakeStore())
    result = player.add_to_playlist("Artist - Missing Song", "alice")
    assert result["error"] == "song_not_found"
    assert result["status"] == 404


def test_no_active_device_does_not_persist():
    store = FakeStore()
    player = app.SpotifyPlayer(FakeSpotifyService(track=_test_track(), fail_on_play=True), store)
    result = player.add_to_playlist("Artist - Song 1", "alice")

    assert result["error"] == "no_active_spotify_device"
    assert result["status"] == 503
    assert store.persisted_playlist == []
    assert store.persisted_history == {}
    assert player.playlist == []


def test_successful_first_track_persists_and_marks_started():
    store = FakeStore()
    service = FakeSpotifyService(track=_test_track())
    player = app.SpotifyPlayer(service, store)
    result = player.add_to_playlist("Artist - Song 1", "alice")

    assert result["success"] is True
    assert player.started is True
    assert service.play_calls == 1
    assert service.queue_calls == 0
    assert store.persisted_playlist == ["track-1"]
    assert "track-1" in store.persisted_history


def test_second_track_uses_queue_path():
    store = FakeStore()
    service = FakeSpotifyService(track=_test_track())
    player = app.SpotifyPlayer(service, store)
    player.started = True
    result = player.add_to_playlist("Artist - Song 1", "alice")

    assert result["success"] is True
    assert service.play_calls == 0
    assert service.queue_calls == 1


def test_admin_credential_store_requires_env(monkeypatch):
    monkeypatch.delenv("ADMIN_USERNAME", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD_HASH", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    try:
        app.AdminCredentialStore()
        assert False, "Expected RuntimeError for missing env vars"
    except RuntimeError:
        pass

    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "pw")
    store = app.AdminCredentialStore()
    assert store.verify_username("admin") is True
    assert store.verify_password("pw") is True
