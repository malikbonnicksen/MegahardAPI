import 'dart:async';

import '../megahard_api/megahard_api.dart';

String toUserMessage(Object error) {
  if (error is TimeoutException) {
    return 'Request timed out. Check your server connection and try again.';
  }

  if (error is MegahardApiException) {
    switch (error.errorCode) {
      case 'song_required':
        return 'Please enter a song before sending a request.';
      case 'query_required':
        return 'Please enter text to search.';
      case 'song_not_found':
        return 'No matching song was found.';
      case 'request_rejected_by_rule':
        return error.message == null
            ? 'Request was rejected by host rules.'
            : 'Request rejected: ${error.message}.';
      case 'guest_cooldown_active':
        return error.message ?? 'Please wait before submitting another request.';
      case 'guest_active_request_cap_reached':
        return error.message ?? 'You already have too many active requests.';
      case 'duplicate_request':
        return 'That song is already in the request pipeline.';
      case 'approved_queue_full':
        return 'The host queue is full right now. Try again later.';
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
