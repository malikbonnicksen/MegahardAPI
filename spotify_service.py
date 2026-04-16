import logging
import time
import spotipy
from spotipy.oauth2 import SpotifyOAuth


class SpotifyServiceError(Exception):
    def __init__(self, error_code, status=502, retryable=False):
        super().__init__(error_code)
        self.error_code = error_code
        self.status = status
        self.retryable = retryable


class SpotifyService:
    SEARCH_RETRIES = 1
    DEVICE_LOOKUP_RETRIES = 1
    RETRY_DELAY_SECONDS = 0.2

    def __init__(self, credential_manager):
        self.logger = logging.getLogger("megahard.spotify.service")
        self.credential_manager = credential_manager
        self.spotify = self._initialize_spotify_client()

    def _initialize_spotify_client(self):
        try:
            client_id, client_secret = self.credential_manager.get_credentials()
        except RuntimeError as e:
            self.logger.error("Spotify credentials are missing or invalid")
            raise SpotifyServiceError("spotify_config_error", status=500) from e

        try:
            auth_manager = SpotifyOAuth(
                client_id=client_id,
                client_secret=client_secret,
                redirect_uri="http://127.0.0.1:6666/",
                scope="user-read-currently-playing user-read-playback-state user-modify-playback-state",
                cache_path=".spotify_token_cache"
            )
            return spotipy.Spotify(auth_manager=auth_manager)
        except Exception as e:
            self.logger.exception("Failed to initialize Spotify client")
            raise SpotifyServiceError("spotify_auth_failed", status=502) from e

    def _map_spotify_exception(self, exc):
        status = getattr(exc, "http_status", None)
        if status in (401, 403):
            return SpotifyServiceError("spotify_auth_failed", status=502)
        if status == 429:
            return SpotifyServiceError("spotify_rate_limited", status=503, retryable=True)
        if status and status >= 500:
            return SpotifyServiceError("spotify_upstream_unavailable", status=503, retryable=True)
        return SpotifyServiceError("spotify_request_failed", status=502)

    def _execute_with_retry(self, operation_name, operation, retries):
        attempt = 0
        while True:
            try:
                return operation()
            except spotipy.exceptions.SpotifyException as e:
                mapped_error = self._map_spotify_exception(e)
                if mapped_error.retryable and attempt < retries:
                    attempt += 1
                    self.logger.warning(
                        "Retrying Spotify %s after transient failure (%s), attempt %s/%s",
                        operation_name,
                        mapped_error.error_code,
                        attempt,
                        retries
                    )
                    time.sleep(self.RETRY_DELAY_SECONDS * attempt)
                    continue
                raise mapped_error from e

    def _is_track_payload_valid(self, track):
        try:
            return (
                isinstance(track, dict)
                and bool(track.get("id"))
                and bool(track.get("name"))
                and track.get("duration_ms") is not None
                and bool(track.get("uri"))
                and isinstance(track.get("artists"), list)
                and len(track["artists"]) > 0
                and bool(track["artists"][0].get("name"))
            )
        except (TypeError, KeyError, IndexError):
            return False

    def search_track(self, song_query):
        try:
            search_result = self._execute_with_retry(
                "search",
                lambda: self.spotify.search(q=song_query, type='track', limit=1),
                retries=self.SEARCH_RETRIES
            )
            tracks = search_result.get("tracks", {}).get("items", [])
            if not tracks:
                return None
            track = tracks[0]
            if not self._is_track_payload_valid(track):
                self.logger.error("Spotify returned malformed track payload")
                raise SpotifyServiceError("spotify_malformed_response", status=502)
            return track
        except SpotifyServiceError:
            raise
        except Exception as e:
            self.logger.exception("Unexpected Spotify search failure")
            raise SpotifyServiceError("spotify_request_failed", status=502) from e

    def get_track_genre(self, track):
        try:
            artist_id = track["artists"][0].get("id")
            if not artist_id:
                return "Unknown"
            artist_info = self._execute_with_retry(
                "artist_lookup",
                lambda: self.spotify.artist(artist_id),
                retries=self.SEARCH_RETRIES
            )
            genres = artist_info.get("genres", [])
            return genres[0] if genres else "Unknown"
        except (KeyError, IndexError, TypeError):
            return "Unknown"
        except SpotifyServiceError:
            self.logger.warning("Failed to load genre from Spotify; defaulting to Unknown")
            return "Unknown"

    def get_active_device_id(self):
        try:
            devices = self._execute_with_retry(
                "device_lookup",
                lambda: self.spotify.devices(),
                retries=self.DEVICE_LOOKUP_RETRIES
            )
            if devices and devices.get("devices"):
                active_device = next(
                    (device for device in devices["devices"] if device.get("is_active")),
                    None
                )
                if active_device:
                    return active_device.get("id")
            self.logger.warning("No active Spotify device found")
            return None
        except SpotifyServiceError:
            self.logger.exception("Spotify device lookup failed")
            raise


    def get_currently_playing_track_id(self):
        try:
            playback = self._execute_with_retry(
                "current_playback",
                lambda: self.spotify.current_playback(),
                retries=self.SEARCH_RETRIES
            )
            item = (playback or {}).get("item")
            if not isinstance(item, dict):
                return None
            return item.get("id")
        except SpotifyServiceError:
            self.logger.warning("Failed to load current playback state from Spotify")
            return None

    def play_track_now(self, track_uri):
        device_id = self.get_active_device_id()
        if not device_id:
            raise SpotifyServiceError("no_active_spotify_device", status=503)
        try:
            self.spotify.start_playback(device_id=device_id, uris=[track_uri], position_ms=0)
        except spotipy.exceptions.SpotifyException as e:
            self.logger.exception("Spotify start playback failed")
            raise self._map_spotify_exception(e) from e

    def queue_track(self, track_uri):
        device_id = self.get_active_device_id()
        if not device_id:
            raise SpotifyServiceError("no_active_spotify_device", status=503)
        try:
            self.spotify.add_to_queue(track_uri, device_id=device_id)
        except spotipy.exceptions.SpotifyException as e:
            self.logger.exception("Spotify queue add failed")
            raise self._map_spotify_exception(e) from e
