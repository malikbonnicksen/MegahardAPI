class MegahardApiException implements Exception {
  final String errorCode;
  final String? message;
  final int statusCode;

  const MegahardApiException({
    required this.errorCode,
    required this.statusCode,
    this.message,
  });

  @override
  String toString() {
    return 'MegahardApiException(statusCode: $statusCode, errorCode: $errorCode, message: $message)';
  }
}
