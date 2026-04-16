import 'track.dart';

class QueueResponse {
  final bool success;
  final List<Track> playlist;

  const QueueResponse({
    required this.success,
    required this.playlist,
  });

  factory QueueResponse.fromJson(Map<String, dynamic> json) {
    final items = (json['playlist'] as List<dynamic>? ?? const [])
        .map((item) => Track.fromJson(item as Map<String, dynamic>))
        .toList();
    return QueueResponse(
      success: json['success'] as bool? ?? false,
      playlist: items,
    );
  }
}
