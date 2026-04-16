import 'package:flutter/foundation.dart';

import '../megahard_api/megahard_api.dart';
import '../ui/error_mapper.dart';

class ConnectedController extends ChangeNotifier {
  final MegahardApiClient apiClient;

  ConnectedController({required this.apiClient});

  bool queueLoading = false;
  bool searchLoading = false;
  bool addLoading = false;

  String? errorMessage;
  String? infoMessage;

  List<Track> queue = const [];
  List<SearchResult> searchResults = const [];

  Future<void> loadQueue() async {
    queueLoading = true;
    errorMessage = null;
    notifyListeners();
    try {
      queue = await apiClient.getQueue();
    } catch (e) {
      errorMessage = toUserMessage(e);
    } finally {
      queueLoading = false;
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

  Future<void> addResultToQueue(SearchResult result) async {
    addLoading = true;
    errorMessage = null;
    infoMessage = null;
    notifyListeners();
    try {
      await apiClient.addToQueue('${result.artist} - ${result.song}', user: 'flutter');
      await loadQueue();
      infoMessage = 'Added "${result.song}" to queue.';
    } catch (e) {
      errorMessage = toUserMessage(e);
    } finally {
      addLoading = false;
      notifyListeners();
    }
  }
}
