import 'package:flutter/material.dart';

import '../controllers/connection_controller.dart';
import 'connected_screen.dart';

class ConnectionScreen extends StatefulWidget {
  const ConnectionScreen({super.key});

  @override
  State<ConnectionScreen> createState() => _ConnectionScreenState();
}

class _ConnectionScreenState extends State<ConnectionScreen> {
  final ConnectionController _controller = ConnectionController();
  final TextEditingController _urlController = TextEditingController();

  @override
  void initState() {
    super.initState();
    _loadSavedUrl();
  }

  Future<void> _loadSavedUrl() async {
    final initialUrl = await _controller.loadInitialUrl();
    if (!mounted) {
      return;
    }
    _urlController.text = initialUrl;
  }

  @override
  void dispose() {
    _controller.dispose();
    _urlController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _controller,
      builder: (context, _) {
        return Scaffold(
          appBar: AppBar(title: const Text('Connect to Megahard Server')),
          body: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text('Paste the host join URL (or direct server URL). It will be saved locally.'),
                const SizedBox(height: 8),
                TextField(
                  controller: _urlController,
                  keyboardType: TextInputType.url,
                  decoration: const InputDecoration(
                    labelText: 'Server base URL',
                    hintText: 'http://192.168.x.x:6666 or megahard://join?...',
                  ),
                ),
                const SizedBox(height: 12),
                Row(
                  children: [
                    ElevatedButton(
                      onPressed: _controller.isChecking
                          ? null
                          : () => _controller.checkConnection(_urlController.text),
                      child: const Text('Check connection'),
                    ),
                    const SizedBox(width: 12),
                    if (_controller.isChecking || _controller.loadingSavedUrl)
                      const SizedBox(
                        width: 20,
                        height: 20,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      ),
                  ],
                ),
                const SizedBox(height: 16),
                if (_controller.errorMessage != null)
                  Text(
                    _controller.errorMessage!,
                    style: const TextStyle(color: Colors.red),
                  ),
                if (_controller.health != null) ...[
                  Text('Health: ${_controller.health!.serviceStatus}'),
                ],
                if (_controller.ready != null) ...[
                  const SizedBox(height: 8),
                  Text('Ready: ${_controller.ready!.ready}'),
                  ..._controller.ready!.checks.entries.map(
                    (entry) => Text('• ${entry.key}: ${entry.value}'),
                  ),
                  if (!_controller.ready!.ready)
                    const Padding(
                      padding: EdgeInsets.only(top: 8),
                      child: Text(
                        'Server is up but not fully ready yet.',
                        style: TextStyle(color: Colors.orange),
                      ),
                    ),
                ],
                const Spacer(),
                SizedBox(
                  width: double.infinity,
                  child: ElevatedButton(
                    onPressed: _controller.hasHealthyConnection && _controller.client != null
                        ? () {
                            Navigator.of(context).push(
                              MaterialPageRoute(
                                builder: (_) => ConnectedScreen(
                                  apiClient: _controller.client!,
                                  baseUrl: _controller.baseUrl!,
                                ),
                              ),
                            );
                          }
                        : null,
                    child: const Text('Join jukebox'),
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
