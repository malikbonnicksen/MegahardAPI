from conftest import import_fresh, install_external_stubs


install_external_stubs()
app = import_fresh("MegahardAPI")


class FakeService:
    def __init__(self):
        self.queue = [{"request_id": 1, "state": "approved", "Artist": "A", "Song": "S", "Duration": 1000, "id": "1"}]
        self.history = {"1": {"user": "alice", "genre": "pop"}}
        self.submit_response = {"success": True, "request": {"request_id": 2, "state": "pending"}}

    def reconcile_playback_state(self):
        return None

    def get_public_queue(self):
        return self.queue

    def get_history(self):
        return self.history

    def submit_request(self, song, user, guest_nickname=None):
        return self.submit_response


class FakeStore:
    def get_system_mode(self):
        return "strict"


class FakeSettingsService:
    def __init__(self):
        self.state_store = FakeStore()

    def get_join_url(self, inferred_base_url=None):
        return "http://127.0.0.1:6666"


def test_health_and_ready_contract():
    health = app.HealthAPI(FakeService())
    payload = health.GET()
    assert payload["success"] is True
    assert payload["service_status"] == "ok"

    ready_api = app.ReadinessAPI({"persistence": True, "spotify": True, "admin_auth": True})
    ready_payload = ready_api.GET()
    assert ready_payload["success"] is True


def test_queue_get_and_requests_post_contract():
    service = FakeService()
    queue_api = app.QueueAPI(service)
    requests_api = app.RequestsAPI(service)

    get_payload = queue_api.GET()
    assert get_payload["success"] is True
    assert "playlist" in get_payload

    app.cherrypy.request.json = {"song": "Artist - Song", "user": "bob"}
    post_payload = requests_api.POST()
    assert post_payload["success"] is True
    assert post_payload["request"]["request_id"] == 2


def test_queue_post_invalid_payload_returns_400():
    api = app.RequestsAPI(FakeService())
    app.cherrypy.request.json = {"song": "   ", "user": "bob"}
    payload = api.POST()
    assert payload["success"] is False
    assert payload["error"] == "song_required"


def test_history_and_settings_endpoint_contract():
    service = FakeService()
    history_api = app.HistoryAPI(service)
    settings_api = app.ConfigAPI(FakeSettingsService())

    history_payload = history_api.GET()
    settings_payload = settings_api.GET()

    assert history_payload["success"] is True
    assert history_payload["history"]["1"]["user"] == "alice"
    assert settings_payload == {"success": True, "system_mode": "strict", "join_url": "http://127.0.0.1:6666"}


def test_root_compatibility_aliases_queue_and_requests_behavior():
    service = FakeService()
    queue_api = app.QueueAPI(service)
    requests_api = app.RequestsAPI(service)
    legacy = app.MegahardAPI(requests_api, queue_api)

    assert legacy.GET()["success"] is True

    app.cherrypy.request.json = {"song": "Artist - Song", "user": "eve"}
    put_payload = legacy.PUT()
    assert put_payload["success"] is True
