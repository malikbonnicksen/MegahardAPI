import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../megahard_api/megahard_api.dart';
import '../ui/error_mapper.dart';

class ConnectedController extends ChangeNotifier {
  final MegahardApiClient apiClient;

  ConnectedController({required this.apiClient});

  static const Duration pollInterval = Duration(seconds: 8);
  static const String nicknameKey = 'megahard_guest_nickname';

  bool queueLoading = false;
  bool searchLoading = false;
  bool addLoading = false;
  bool refreshInProgress = false;
  bool nicknameLoading = false;

  String? errorMessage;
  String? infoMessage;
  String systemMode = 'strict';
  String nickname = '';

  List<Track> queue = const [];
  List<SearchResult> searchResults = const [];

  Timer? _pollTimer;
  Future<void>? _refreshFuture;

  Track? get nowPlaying {
    try {
      return queue.firstWhere((item) => item.state == RequestState.playing);
    } catch (_) {
      return null;
    }
  }

  List<Track> get upNext {
    final playingRequestIds = queue
        .where((item) => item.state == RequestState.playing)
        .map((item) => item.requestId)
        .toSet();

    return queue
        .where(
          (item) =>
              item.state == RequestState.approved &&
              !playingRequestIds.contains(item.requestId),
        )
        .toList();
  }

  Future<void> initialize() async {
    await loadNickname();
    await refreshData(initialLoad: true);
    startPolling();
  }

  Future<void> loadNickname() async {
    nicknameLoading = true;
    notifyListeners();
    try {
      final prefs = await SharedPreferences.getInstance();
      nickname = prefs.getString(nicknameKey)?.trim() ?? '';
    } finally {
      nicknameLoading = false;
      notifyListeners();
    }
  }

  Future<void> setNickname(String value) async {
    final normalized = value.trim();
    nickname = normalized;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(nicknameKey, normalized);
    infoMessage = normalized.isEmpty
        ? 'Nickname cleared. Set one before submitting requests.'
        : 'Nickname saved as "$normalized".';
    notifyListeners();
  }

  void startPolling() {
    if (_pollTimer != null) {
      return;
    }
    _pollTimer = Timer.periodic(
      pollInterval,
      (_) => refreshData(),
    );
  }

  void stopPolling() {
    _pollTimer?.cancel();
    _pollTimer = null;
  }

  Future<void> refreshData({bool initialLoad = false}) {
    if (_refreshFuture != null) {
      return _refreshFuture!;
    }

    _refreshFuture = _doRefresh(initialLoad: initialLoad).whenComplete(() {
      _refreshFuture = null;
    });
    return _refreshFuture!;
  }

  Future<void> _doRefresh({required bool initialLoad}) async {
    refreshInProgress = true;
    if (initialLoad || queue.isEmpty) {
      queueLoading = true;
    }
    notifyListeners();

    try {
      final results = await Future.wait([
        apiClient.getQueue(),
        apiClient.getSettings(),
      ]);

      queue = results[0] as List<Track>;
      final settings = results[1] as PublicSettingsResponse;
      systemMode = settings.systemMode;
      errorMessage = null;
    } catch (e) {
      errorMessage = toUserMessage(e);
    } finally {
      queueLoading = false;
      refreshInProgress = false;
      notifyListeners();
    }
  }

  Future<void> search(String query) async {
    searchLoading = true;
    errorMessage = null;
    notifyListeners();
    try {
      searchResults = await apiClient.search(query);
      if (searchResults.isEmpty) {
        infoMessage = 'No results found.';
      } else {
        infoMessage = null;
      }
    } catch (e) {
      errorMessage = toUserMessage(e);
      searchResults = const [];
    } finally {
      searchLoading = false;
      notifyListeners();
    }
  }

  Future<void> submitResult(SearchResult result) async {
    if (addLoading) {
      return;
    }
    final nick = nickname.trim();
    if (nick.isEmpty) {
      errorMessage = 'Set a nickname before submitting requests.';
      notifyListeners();
      return;
    }

    addLoading = true;
    errorMessage = null;
    infoMessage = null;
    notifyListeners();

    try {
      final response = await apiClient.submitRequest(
        '${result.artist} - ${result.song}',
        user: 'flutter-guest',
        nickname: nick,
      );

      await refreshData();

      switch (response.request.state) {
        case RequestState.pending:
          infoMessage = 'Request sent as $nick: "${result.song}" is pending host approval.';
          break;
        case RequestState.approved:
          infoMessage = 'Request approved for $nick: "${result.song}" is in the queue.';
          break;
        case RequestState.rejected:
          infoMessage =
              'Request rejected for $nick: ${response.request.rejectionReason ?? 'blocked by host rules'}.';
          break;
        default:
          infoMessage = 'Request submitted as $nick.';
      }
    } catch (e) {
      errorMessage = toUserMessage(e);
    } finally {
      addLoading = false;
      notifyListeners();
    }
  }

  @override
  void dispose() {
    stopPolling();
    super.dispose();
  }
}
