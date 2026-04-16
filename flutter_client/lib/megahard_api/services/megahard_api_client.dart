import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import '../exceptions/megahard_api_exception.dart';
import '../models/api_error.dart';
import '../models/health_status.dart';
import '../models/history_response.dart';
import '../models/public_settings_response.dart';
import '../models/queue_response.dart';
import '../models/ready_status.dart';
import '../models/request_submission_response.dart';
import '../models/search_result.dart';
import '../models/track.dart';

class MegahardApiClient {
  final String baseUrl;
  final Duration timeout;
  final int getRetryCount;
  final http.Client _httpClient;

  MegahardApiClient({
    required this.baseUrl,
    http.Client? httpClient,
    this.timeout = const Duration(seconds: 8),
    this.getRetryCount = 1,
  }) : _httpClient = httpClient ?? http.Client();

  Future<List<Track>> getQueue() async {
    final json = await _get('/queue');
    final response = QueueResponse.fromJson(json);
    _ensureSuccess(json, 200);
    return response.playlist;
  }

  Future<RequestSubmissionResponse> submitRequest(String song, {String? user, String? nickname}) async {
    if (song.trim().isEmpty) {
      throw const MegahardApiException(
        errorCode: 'song_required',
        statusCode: 400,
        message: 'Song text cannot be empty',
      );
    }
    final payload = <String, dynamic>{'song': song};
    if (user != null && user.trim().isNotEmpty) {
      payload['user'] = user;
    }
    if (nickname != null && nickname.trim().isNotEmpty) {
      payload['nickname'] = nickname;
    }
    final json = await _post('/requests', payload);
    _ensureSuccess(json, 200);
    return RequestSubmissionResponse.fromJson(json);
  }

  Future<void> addToQueue(String song, {String? user}) async {
    await submitRequest(song, user: user, nickname: user);
  }

  Future<List<SearchResult>> search(String query) async {
    if (query.trim().isEmpty) {
      throw const MegahardApiException(
        errorCode: 'query_required',
        statusCode: 400,
        message: 'Search query cannot be empty',
      );
    }
    final json = await _get('/search', queryParameters: {'q': query});
    _ensureSuccess(json, 200);
    final items = (json['results'] as List<dynamic>? ?? const [])
        .map((item) => SearchResult.fromJson(item as Map<String, dynamic>))
        .toList();
    return items;
  }

  Future<PublicSettingsResponse> getSettings() async {
    final json = await _get('/settings');
    _ensureSuccess(json, 200);
    return PublicSettingsResponse.fromJson(json);
  }

  Future<Map<String, dynamic>> getHistory() async {
    final response = await getHistoryResponse();
    return response.history.map((key, value) => MapEntry(
          key,
          {'user': value.user, 'genre': value.genre},
        ));
  }

  Future<HistoryResponse> getHistoryResponse() async {
    final json = await _get('/history');
    _ensureSuccess(json, 200);
    return HistoryResponse.fromJson(json);
  }

  Future<HealthStatus> getHealth() async {
    final json = await _get('/health');
    _ensureSuccess(json, 200);
    return HealthStatus.fromJson(json);
  }

  Future<ReadyStatus> getReady() async {
    final json = await _get('/ready');
    _ensureSuccess(json, 200);
    return ReadyStatus.fromJson(json);
  }

  Future<Map<String, dynamic>> _get(
    String path, {
    Map<String, String>? queryParameters,
  }) async {
    final uri = _buildUri(path, queryParameters: queryParameters);
    int attempt = 0;
    while (true) {
      try {
        final response = await _httpClient.get(uri).timeout(timeout);
        final json = _decodeJsonOrThrow(response.body, response.statusCode);
        _throwIfApiError(json, response.statusCode);
        if (response.statusCode >= 500 && attempt < getRetryCount) {
          attempt += 1;
          continue;
        }
        return json;
      } on TimeoutException {
        if (attempt < getRetryCount) {
          attempt += 1;
          continue;
        }
        rethrow;
      }
    }
  }

  Future<Map<String, dynamic>> _post(
    String path,
    Map<String, dynamic> payload,
  ) async {
    final uri = _buildUri(path);
    final response = await _httpClient
        .post(
          uri,
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode(payload),
        )
        .timeout(timeout);

    final json = _decodeJsonOrThrow(response.body, response.statusCode);
    _throwIfApiError(json, response.statusCode);
    return json;
  }

  Uri _buildUri(
    String path, {
    Map<String, String>? queryParameters,
  }) {
    final normalizedBase = baseUrl.endsWith('/') ? baseUrl.substring(0, baseUrl.length - 1) : baseUrl;
    return Uri.parse('$normalizedBase$path').replace(queryParameters: queryParameters);
  }

  Map<String, dynamic> _decodeJsonOrThrow(String body, int statusCode) {
    try {
      return jsonDecode(body) as Map<String, dynamic>;
    } catch (_) {
      throw MegahardApiException(
        errorCode: 'invalid_json_response',
        statusCode: statusCode,
        message: 'Response could not be parsed as JSON',
      );
    }
  }

  void _throwIfApiError(Map<String, dynamic> json, int statusCode) {
    final success = json['success'];
    if (statusCode >= 400 || success == false) {
      final apiError = ApiError.fromJson(json);
      throw MegahardApiException(
        errorCode: apiError.error,
        message: apiError.message,
        statusCode: statusCode,
      );
    }
  }

  void _ensureSuccess(Map<String, dynamic> json, int expectedStatus) {
    if (json['success'] != true) {
      final apiError = ApiError.fromJson(json);
      throw MegahardApiException(
        errorCode: apiError.error,
        message: apiError.message,
        statusCode: expectedStatus,
      );
    }
  }

  void dispose() {
    _httpClient.close();
  }
}
