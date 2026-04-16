import '../megahard_api/megahard_api.dart';

String toUserMessage(Object error) {
  if (error is MegahardApiException) {
    switch (error.errorCode) {
      case 'song_required':
        return 'Please enter a song before adding.';
      case 'query_required':
        return 'Please enter text to search.';
      case 'song_not_found':
        return 'No matching song was found.';
      case 'no_active_spotify_device':
        return 'No active Spotify device found on the server.';
      case 'spotify_auth_failed':
      case 'spotify_config_error':
        return 'Server Spotify configuration/auth is not ready.';
      case 'spotify_rate_limited':
        return 'Spotify rate-limited the request. Please try again.';
      case 'not_ready':
        return 'Server is up but not ready yet.';
      default:
        return error.message ?? 'Request failed (${error.errorCode}).';
    }
  }
  return 'Something went wrong. Please try again.';
}
