class SearchResult {
  final String id;
  final String artist;
  final String song;
  final int durationMs;
  final String genre;

  const SearchResult({
    required this.id,
    required this.artist,
    required this.song,
    required this.durationMs,
    required this.genre,
  });

  factory SearchResult.fromJson(Map<String, dynamic> json) {
    return SearchResult(
      id: json['id'] as String,
      artist: json['artist'] as String,
      song: json['song'] as String,
      durationMs: json['duration_ms'] as int,
      genre: json['genre'] as String,
    );
  }
}
