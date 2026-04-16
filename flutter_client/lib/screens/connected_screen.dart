import 'package:flutter/material.dart';

import '../controllers/connected_controller.dart';
import '../megahard_api/megahard_api.dart';

class ConnectedScreen extends StatefulWidget {
  final MegahardApiClient apiClient;
  final String baseUrl;

  const ConnectedScreen({
    super.key,
    required this.apiClient,
    required this.baseUrl,
  });

  @override
  State<ConnectedScreen> createState() => _ConnectedScreenState();
}

class _ConnectedScreenState extends State<ConnectedScreen> {
  late final ConnectedController _controller;
  final TextEditingController _searchController = TextEditingController();
  final TextEditingController _nicknameController = TextEditingController();

  @override
  void initState() {
    super.initState();
    _controller = ConnectedController(apiClient: widget.apiClient);
    _controller.initialize().then((_) {
      if (mounted) {
        _nicknameController.text = _controller.nickname;
      }
    });
  }

  @override
  void dispose() {
    _controller.dispose();
    _searchController.dispose();
    _nicknameController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _controller,
      builder: (context, _) {
        return Scaffold(
          appBar: AppBar(
            title: Text('Jukebox: ${widget.baseUrl}'),
            actions: [
              IconButton(
                onPressed: _controller.refreshInProgress ? null : _controller.refreshData,
                icon: const Icon(Icons.refresh),
                tooltip: 'Refresh now',
              ),
            ],
          ),
          body: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Guest mode: submit requests to the host-controlled jukebox.',
                  style: Theme.of(context).textTheme.bodySmall,
                ),
                Text(
                  'Current mode: ${_controller.systemMode}',
                  style: Theme.of(context).textTheme.bodySmall,
                ),
                const SizedBox(height: 8),
                Row(
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _nicknameController,
                        decoration: const InputDecoration(
                          labelText: 'Nickname',
                          hintText: 'Choose a room nickname',
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    ElevatedButton(
                      onPressed: _controller.nicknameLoading
                          ? null
                          : () => _controller.setNickname(_nicknameController.text),
                      child: const Text('Save'),
                    ),
                  ],
                ),
                if (_controller.nickname.trim().isEmpty)
                  const Text(
                    'Set a nickname to submit requests.',
                    style: TextStyle(color: Colors.orange),
                  ),
                const SizedBox(height: 8),
                if (_controller.refreshInProgress)
                  const Text(
                    'Refreshing queue…',
                    style: TextStyle(color: Colors.blueGrey),
                  ),
                if (_controller.errorMessage != null)
                  Text(
                    _controller.errorMessage!,
                    style: const TextStyle(color: Colors.red),
                  ),
                if (_controller.infoMessage != null)
                  Text(
                    _controller.infoMessage!,
                    style: const TextStyle(color: Colors.green),
                  ),
                const SizedBox(height: 8),
                const Text('Now playing', style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
                const SizedBox(height: 6),
                if (_controller.queueLoading)
                  const LinearProgressIndicator()
                else if (_controller.nowPlaying == null)
                  const Text('Nothing is currently playing from approved requests.')
                else
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text('${_controller.nowPlaying!.artist} — ${_controller.nowPlaying!.song}'),
                    subtitle: Text(
                      'Requested by: ${_controller.nowPlaying!.guestNickname ?? 'guest'}',
                    ),
                  ),
                const SizedBox(height: 8),
                const Text('Public queue', style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
                const SizedBox(height: 6),
                if (_controller.queueLoading)
                  const SizedBox.shrink()
                else if (_controller.upNext.isEmpty)
                  const Text('No approved tracks are waiting right now.')
                else
                  SizedBox(
                    height: 120,
                    child: ListView.builder(
                      itemCount: _controller.upNext.length,
                      itemBuilder: (context, index) {
                        final item = _controller.upNext[index];
                        return ListTile(
                          dense: true,
                          contentPadding: EdgeInsets.zero,
                          title: Text('${item.artist} — ${item.song}'),
                          subtitle: Text('By ${item.guestNickname ?? 'guest'}'),
                        );
                      },
                    ),
                  ),
                const Divider(height: 24),
                Row(
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _searchController,
                        decoration: const InputDecoration(
                          labelText: 'Search songs',
                          hintText: 'Artist or song',
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    ElevatedButton(
                      onPressed: (_controller.searchLoading ||
                              _controller.addLoading ||
                              _controller.refreshInProgress)
                          ? null
                          : () => _controller.search(_searchController.text),
                      child: const Text('Search'),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                if (_controller.searchLoading || _controller.addLoading)
                  const LinearProgressIndicator(),
                const SizedBox(height: 8),
                const Text('Search results', style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
                const SizedBox(height: 8),
                Expanded(
                  child: _controller.searchResults.isEmpty
                      ? const Text('No results yet. Search and submit a request for host approval.')
                      : ListView.builder(
                          itemCount: _controller.searchResults.length,
                          itemBuilder: (context, index) {
                            final result = _controller.searchResults[index];
                            return ListTile(
                              title: Text('${result.artist} — ${result.song}'),
                              subtitle: Text('Genre: ${result.genre}'),
                              trailing: IconButton(
                                icon: const Icon(Icons.send),
                                onPressed: _controller.addLoading || _controller.refreshInProgress
                                    ? null
                                    : () => _controller.submitResult(result),
                                tooltip: 'Submit request',
                              ),
                            );
                          },
                        ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}
