from conftest import import_fresh, install_external_stubs


install_external_stubs()
app = import_fresh("MegahardAPI")


class FakePlayer:
    def __init__(self):
        self.playlist = [{"Artist": "A", "Song": "S", "Duration": 1000, "id": "1"}]
        self.history = {"1": {"user": "alice", "genre": "pop"}}
        self.last_add = None
        self.search_response = {"success": True, "results": []}

    def get_playlist(self):
        return self.playlist

    def get_user_history(self):
        return self.history

    def add_to_playlist(self, song, user):
        self.last_add = (song, user)
        return {"success": True, "message": "added"}

    def search_tracks(self, query):
        return self.search_response


def test_health_endpoint_contract():
    player = FakePlayer()
    health = app.HealthAPI(player)
    payload = health.GET()
    assert payload["success"] is True
    assert payload["service_status"] == "ok"


def test_ready_endpoint_contract_ready_and_not_ready():
    ready_api = app.ReadinessAPI({"persistence": True, "spotify": True, "admin_auth": True})
    ready_payload = ready_api.GET()
    assert ready_payload["success"] is True
    assert ready_payload["ready"] is True

    not_ready_api = app.ReadinessAPI({"persistence": True, "spotify": False, "admin_auth": True})
    not_ready_payload = not_ready_api.GET()
    assert not_ready_payload["success"] is False
    assert not_ready_payload["ready"] is False
    assert not_ready_payload["error"] == "not_ready"
    assert app.cherrypy.response.status == 503


def test_queue_get_and_post_contract():
    player = FakePlayer()
    queue_api = app.QueueAPI(player)

    get_payload = queue_api.GET()
    assert get_payload["success"] is True
    assert "playlist" in get_payload

    app.cherrypy.request.json = {"song": "Artist - Song", "user": "bob"}
    post_payload = queue_api.POST()
    assert post_payload == {"success": True, "message": "added"}
    assert player.last_add == ("Artist - Song", "bob")


def test_queue_post_invalid_payload_returns_400():
    queue_api = app.QueueAPI(FakePlayer())
    app.cherrypy.request.json = {"song": "   ", "user": "bob"}
    payload = queue_api.POST()
    assert payload["success"] is False
    assert payload["error"] == "song_required"
    assert app.cherrypy.response.status == 400


def test_search_contract_and_validation():
    player = FakePlayer()
    search_api = app.SearchAPI(player)

    missing_query = search_api.GET(q=None)
    assert missing_query["error"] == "query_required"
    assert app.cherrypy.response.status == 400

    player.search_response = {"success": True, "results": [{"id": "1"}]}
    ok_payload = search_api.GET(q="abba")
    assert ok_payload == {"success": True, "results": [{"id": "1"}]}


def test_history_endpoint_contract():
    player = FakePlayer()
    history_api = app.HistoryAPI(player)
    payload = history_api.GET()
    assert payload["success"] is True
    assert payload["history"]["1"]["user"] == "alice"


def test_root_compatibility_aliases_queue_behavior():
    player = FakePlayer()
    queue_api = app.QueueAPI(player)
    legacy = app.MegahardAPI(queue_api)

    assert legacy.GET()["success"] is True

    app.cherrypy.request.json = {"song": "Artist - Song", "user": "eve"}
    put_payload = legacy.PUT()
    assert put_payload["success"] is True
    assert player.last_add == ("Artist - Song", "eve")
