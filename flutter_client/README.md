# Megahard Flutter API Layer

This folder contains a UI-agnostic Dart API client + typed models for the Megahard backend.

## Files

- `lib/megahard_api/models/*` – typed response/request models
- `lib/megahard_api/exceptions/megahard_api_exception.dart` – common API exception
- `lib/megahard_api/services/megahard_api_client.dart` – HTTP client wrapper
- `lib/megahard_api/megahard_api.dart` – barrel export

## Dependency

Add `http` to your Flutter app:

```yaml
dependencies:
  http: ^1.2.2
```

## Example usage

```dart
import 'package:your_app/megahard_api/megahard_api.dart';

final api = MegahardApiClient(baseUrl: 'http://127.0.0.1:6666');

Future<void> runDemo() async {
  try {
    await api.addToQueue('Daft Punk - One More Time', user: 'alice');
    final queue = await api.getQueue();
    final search = await api.search('Daft Punk');
    final health = await api.getHealth();
    final ready = await api.getReady();

    print('Queue length: ${queue.length}');
    print('Search results: ${search.length}');
    print('Health: ${health.serviceStatus}, Ready: ${ready.ready}');
  } on MegahardApiException catch (e) {
    print('API failure ${e.statusCode}: ${e.errorCode} (${e.message})');
  } finally {
    api.dispose();
  }
}
```

## Contract assumptions

This layer is aligned with `openapi.json` and backend behavior:

- `success=true` indicates successful operation.
- Error format is expected as:
  - `{ "success": false, "error": "error_code", "message": "optional" }`
- Preferred routes:
  - `/queue` (GET/POST), `/search`, `/history`, `/health`, `/ready`
- Legacy root aliases (`/` GET/PUT) are intentionally not used by this client layer.
