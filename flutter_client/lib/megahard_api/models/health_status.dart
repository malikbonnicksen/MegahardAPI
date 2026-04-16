class HealthStatus {
  final bool success;
  final String serviceStatus;

  const HealthStatus({
    required this.success,
    required this.serviceStatus,
  });

  factory HealthStatus.fromJson(Map<String, dynamic> json) {
    return HealthStatus(
      success: json['success'] as bool? ?? false,
      serviceStatus: json['service_status'] as String? ?? 'unknown',
    );
  }
}
