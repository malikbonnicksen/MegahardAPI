class ReadyStatus {
  final bool success;
  final bool ready;
  final Map<String, bool> checks;

  const ReadyStatus({
    required this.success,
    required this.ready,
    required this.checks,
  });

  factory ReadyStatus.fromJson(Map<String, dynamic> json) {
    final rawChecks = json['checks'] as Map<String, dynamic>? ?? const {};
    final checks = rawChecks.map(
      (key, value) => MapEntry(key, value as bool? ?? false),
    );
    return ReadyStatus(
      success: json['success'] as bool? ?? false,
      ready: json['ready'] as bool? ?? false,
      checks: checks,
    );
  }
}
