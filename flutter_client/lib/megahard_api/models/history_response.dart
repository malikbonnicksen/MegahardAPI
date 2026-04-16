class HistoryEntry {
  final String user;
  final String genre;

  const HistoryEntry({
    required this.user,
    required this.genre,
  });

  factory HistoryEntry.fromJson(Map<String, dynamic> json) {
    return HistoryEntry(
      user: json['user'] as String,
      genre: json['genre'] as String,
    );
  }
}

class HistoryResponse {
  final bool success;
  final Map<String, HistoryEntry> history;

  const HistoryResponse({
    required this.success,
    required this.history,
  });

  factory HistoryResponse.fromJson(Map<String, dynamic> json) {
    final raw = json['history'] as Map<String, dynamic>? ?? const {};
    final parsed = raw.map(
      (trackId, value) => MapEntry(
        trackId,
        HistoryEntry.fromJson(value as Map<String, dynamic>),
      ),
    );
    return HistoryResponse(
      success: json['success'] as bool? ?? false,
      history: parsed,
    );
  }
}
