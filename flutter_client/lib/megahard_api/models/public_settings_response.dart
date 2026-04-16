class PublicSettingsResponse {
  final bool success;
  final String systemMode;
  final String? joinUrl;

  const PublicSettingsResponse({
    required this.success,
    required this.systemMode,
    required this.joinUrl,
  });

  factory PublicSettingsResponse.fromJson(Map<String, dynamic> json) {
    return PublicSettingsResponse(
      success: json['success'] as bool? ?? false,
      systemMode: json['system_mode'] as String? ?? 'strict',
      joinUrl: json['join_url'] as String?,
    );
  }
}
