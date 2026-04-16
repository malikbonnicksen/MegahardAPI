class Track {
  final String id;
  final String artist;
  final String song;
  final int durationMs;

  const Track({
    required this.id,
    required this.artist,
    required this.song,
    required this.durationMs,
  });

  factory Track.fromJson(Map<String, dynamic> json) {
    return Track(
      id: json['id'] as String,
      artist: json['Artist'] as String,
      song: json['Song'] as String,
      durationMs: json['Duration'] as int,
    );
  }
}
