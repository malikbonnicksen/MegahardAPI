class ApiError {
  final bool success;
  final String error;
  final String? message;

  const ApiError({
    required this.success,
    required this.error,
    this.message,
  });

  factory ApiError.fromJson(Map<String, dynamic> json) {
    return ApiError(
      success: json['success'] as bool? ?? false,
      error: json['error'] as String? ?? 'unknown_error',
      message: json['message'] as String?,
    );
  }
}
