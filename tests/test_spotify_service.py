from conftest import import_fresh, install_external_stubs


install_external_stubs()
spotify_service = import_fresh("spotify_service")


def _new_service_without_init():
    service = spotify_service.SpotifyService.__new__(spotify_service.SpotifyService)
    service.logger = type("Logger", (), {"warning": lambda *a, **k: None, "exception": lambda *a, **k: None})()
    service.RETRY_DELAY_SECONDS = 0
    return service


def test_map_spotify_exception_categories():
    service = _new_service_without_init()
    err_429 = service._map_spotify_exception(spotify_service.spotipy.exceptions.SpotifyException(http_status=429))
    err_503 = service._map_spotify_exception(spotify_service.spotipy.exceptions.SpotifyException(http_status=503))
    err_401 = service._map_spotify_exception(spotify_service.spotipy.exceptions.SpotifyException(http_status=401))

    assert err_429.error_code == "spotify_rate_limited"
    assert err_429.retryable is True
    assert err_503.error_code == "spotify_upstream_unavailable"
    assert err_503.retryable is True
    assert err_401.error_code == "spotify_auth_failed"
    assert err_401.retryable is False


def test_execute_with_retry_retries_transient_once():
    service = _new_service_without_init()
    calls = {"count": 0}

    def flaky_operation():
        calls["count"] += 1
        if calls["count"] == 1:
            raise spotify_service.spotipy.exceptions.SpotifyException(http_status=429)
        return "ok"

    result = service._execute_with_retry("search", flaky_operation, retries=1)
    assert result == "ok"
    assert calls["count"] == 2


def test_execute_with_retry_does_not_retry_non_retryable():
    service = _new_service_without_init()
    calls = {"count": 0}

    def auth_failure():
        calls["count"] += 1
        raise spotify_service.spotipy.exceptions.SpotifyException(http_status=401)

    try:
        service._execute_with_retry("search", auth_failure, retries=1)
        assert False, "Expected SpotifyServiceError"
    except spotify_service.SpotifyServiceError as e:
        assert e.error_code == "spotify_auth_failed"
    assert calls["count"] == 1


def test_play_track_now_does_not_retry_mutation():
    service = _new_service_without_init()
    service.get_active_device_id = lambda: "device-1"
    calls = {"count": 0}

    class SpotifyStub:
        def start_playback(self, **kwargs):
            calls["count"] += 1
            raise spotify_service.spotipy.exceptions.SpotifyException(http_status=429)

    service.spotify = SpotifyStub()

    try:
        service.play_track_now("spotify:track:abc")
        assert False, "Expected SpotifyServiceError"
    except spotify_service.SpotifyServiceError as e:
        assert e.error_code == "spotify_rate_limited"
    assert calls["count"] == 1
