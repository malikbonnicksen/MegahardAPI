import 'package:flutter/foundation.dart';

import '../megahard_api/megahard_api.dart';
import '../ui/error_mapper.dart';

class ConnectionController extends ChangeNotifier {
  bool isChecking = false;
  String? errorMessage;
  HealthStatus? health;
  ReadyStatus? ready;
  String? baseUrl;
  MegahardApiClient? _client;

  MegahardApiClient? get client => _client;

  bool get hasHealthyConnection => health?.success == true;

  Future<bool> checkConnection(String inputUrl) async {
    final normalized = _normalizeUrl(inputUrl);
    if (normalized == null) {
      errorMessage = 'Please enter a valid URL (e.g. http://127.0.0.1:6666).';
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

  String? _normalizeUrl(String input) {
    final trimmed = input.trim();
    if (trimmed.isEmpty) {
      return null;
    }
    final uri = Uri.tryParse(trimmed);
    if (uri == null || !uri.hasScheme || uri.host.isEmpty) {
      return null;
    }
    return trimmed.endsWith('/') ? trimmed.substring(0, trimmed.length - 1) : trimmed;
  }

  @override
  void dispose() {
    _client?.dispose();
    super.dispose();
  }
}
