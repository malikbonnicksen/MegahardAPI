import 'request_state.dart';

class Track {
  final String id;
  final String artist;
  final String song;
  final int durationMs;
  final int? requestId;
  final RequestState state;
  final String? guestNickname;

  const Track({
    required this.id,
    required this.artist,
    required this.song,
    required this.durationMs,
    required this.requestId,
    required this.state,
    required this.guestNickname,
  });

  factory Track.fromJson(Map<String, dynamic> json) {
    return Track(
      id: json['id'] as String? ?? '',
      artist: json['Artist'] as String? ?? '',
      song: json['Song'] as String? ?? '',
      durationMs: json['Duration'] as int? ?? 0,
      requestId: json['request_id'] as int?,
      state: RequestState.fromString(json['state'] as String?),
      guestNickname: json['guest_nickname'] as String?,
    );
  }
}
