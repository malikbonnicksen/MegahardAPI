import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../megahard_api/megahard_api.dart';
import '../ui/error_mapper.dart';

class ConnectionController extends ChangeNotifier {
  static const _savedBaseUrlKey = 'megahard_base_url';

  bool isChecking = false;
  bool loadingSavedUrl = false;
  String? errorMessage;
  HealthStatus? health;
  ReadyStatus? ready;
  String? baseUrl;
  MegahardApiClient? _client;

  MegahardApiClient? get client => _client;

  bool get hasHealthyConnection => health?.success == true;

  Future<String> loadInitialUrl() async {
    loadingSavedUrl = true;
    notifyListeners();
    try {
      final prefs = await SharedPreferences.getInstance();
      return prefs.getString(_savedBaseUrlKey) ?? 'http://127.0.0.1:6666';
    } finally {
      loadingSavedUrl = false;
      notifyListeners();
    }
  }

  Future<bool> checkConnection(String inputUrl) async {
    final normalized = _extractNormalizedBaseUrl(inputUrl);
    if (normalized == null) {
      errorMessage = 'Please enter a valid join URL or server URL (e.g. http://192.168.1.10:6666).';
      notifyListeners();
      return false;
    }

    isChecking = true;
    errorMessage = null;
    notifyListeners();

    final probeClient = MegahardApiClient(baseUrl: normalized);
    try {
      final healthResult = await probeClient.getHealth();
      final readyResult = await probeClient.getReady();

      baseUrl = normalized;
      health = healthResult;
      ready = readyResult;
      _client?.dispose();
      _client = probeClient;

      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(_savedBaseUrlKey, normalized);

      isChecking = false;
      notifyListeners();
      return true;
    } catch (e) {
      probeClient.dispose();
      errorMessage = toUserMessage(e);
      health = null;
      ready = null;
      isChecking = false;
      notifyListeners();
      return false;
    }
  }

  String? _extractNormalizedBaseUrl(String input) {
    final trimmed = input.trim();
    if (trimmed.isEmpty) {
      return null;
    }

    // Supported wrapper format: megahard://join?server=http%3A%2F%2F192.168.1.10%3A6666
    final wrapped = Uri.tryParse(trimmed);
    if (wrapped != null && wrapped.scheme == 'megahard' && wrapped.host == 'join') {
      final server = wrapped.queryParameters['server'];
      if (server == null || server.trim().isEmpty) {
        return null;
      }
      return _normalizeUrl(server);
    }

    return _normalizeUrl(trimmed);
  }

  String? _normalizeUrl(String input) {
    final uri = Uri.tryParse(input.trim());
    if (uri == null || !uri.hasScheme || uri.host.isEmpty) {
      return null;
    }
    final normalized = input.trim();
    return normalized.endsWith('/') ? normalized.substring(0, normalized.length - 1) : normalized;
  }

  @override
  void dispose() {
    _client?.dispose();
    super.dispose();
  }
}
