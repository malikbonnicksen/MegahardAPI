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

  @override
  void initState() {
    super.initState();
    _controller = ConnectedController(apiClient: widget.apiClient);
    _controller.loadQueue();
  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _controller,
      builder: (context, _) {
        return Scaffold(
          appBar: AppBar(
            title: Text('Megahard: ${widget.baseUrl}'),
            actions: [
              IconButton(
                onPressed: _controller.queueLoading ? null : _controller.loadQueue,
                icon: const Icon(Icons.refresh),
                tooltip: 'Refresh queue',
              ),
            ],
          ),
          body: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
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
                const Text('Queue', style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
                const SizedBox(height: 8),
                if (_controller.queueLoading)
                  const LinearProgressIndicator()
                else if (_controller.queue.isEmpty)
                  const Text('Queue is empty.')
                else
                  SizedBox(
                    height: 140,
                    child: ListView.builder(
                      itemCount: _controller.queue.length,
                      itemBuilder: (context, index) {
                        final item = _controller.queue[index];
                        return ListTile(
                          dense: true,
                          contentPadding: EdgeInsets.zero,
                          title: Text('${item.artist} — ${item.song}'),
                          subtitle: Text('Track ID: ${item.id}'),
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
                          labelText: 'Search',
                          hintText: 'Artist or song',
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    ElevatedButton(
                      onPressed: _controller.searchLoading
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
                      ? const Text('No results yet. Try searching for a song.')
                      : ListView.builder(
                          itemCount: _controller.searchResults.length,
                          itemBuilder: (context, index) {
                            final result = _controller.searchResults[index];
                            return ListTile(
                              title: Text('${result.artist} — ${result.song}'),
                              subtitle: Text('Genre: ${result.genre}'),
                              trailing: IconButton(
                                icon: const Icon(Icons.add),
                                onPressed: _controller.addLoading
                                    ? null
                                    : () => _controller.addResultToQueue(result),
                                tooltip: 'Add to queue',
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
