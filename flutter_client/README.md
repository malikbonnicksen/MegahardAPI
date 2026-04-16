# Megahard Flutter API Layer

This folder contains a UI-agnostic Dart API client + typed models for the Megahard backend.

## Files

- `lib/megahard_api/models/*` – typed response/request models
- `lib/megahard_api/exceptions/megahard_api_exception.dart` – common API exception
- `lib/megahard_api/services/megahard_api_client.dart` – HTTP client wrapper
- `lib/megahard_api/megahard_api.dart` – barrel export

## Dependency

```yaml
dependencies:
  http: ^1.2.2
  shared_preferences: ^2.3.2
```

## Moderated queue guest-flow notes

### What changed

- Client submission now targets moderated request semantics via `POST /requests` (`submitRequest`) rather than assuming direct queue insertion.
- Added request/state-aware models:
  - `RequestState`
  - `RequestSubmissionResponse` / `SubmittedRequest`
  - `PublicSettingsResponse`
- Queue items now parse `state` and `request_id`, enabling guest UI to show now-playing and approved public queue.
- Connection URL is persisted locally and reused on app restart.

### Moderated request feedback handling

- After submit, UI feedback depends on request state:
  - `pending` → “pending host approval”
  - `approved` → “added to public queue”
  - `rejected` → includes backend rejection reason when available
- API error `request_rejected_by_rule` is surfaced with backend `message` where possible.

### Backend response assumptions

- `POST /requests` returns:
  - `{ "success": true, "request": { ... , "state": "pending|approved|rejected|..." } }` on accepted requests.
- Queue payload (`GET /queue`) includes only public playable entries (`approved` and `playing`) and may include `state` + `request_id`.
- `GET /settings` returns `{ "success": true, "system_mode": "strict|party" }`.
- Error shape remains `{ "success": false, "error": "...", "message": "optional" }`.

## Example usage

```dart
import 'package:your_app/megahard_api/megahard_api.dart';

final api = MegahardApiClient(baseUrl: 'http://127.0.0.1:6666');

Future<void> runDemo() async {
  try {
    final submit = await api.submitRequest('Daft Punk - One More Time', user: 'alice');
    final queue = await api.getQueue();
    final search = await api.search('Daft Punk');
    final settings = await api.getSettings();

    print('Submitted state: ${submit.request.state}');
    print('Queue length: ${queue.length}');
    print('Search results: ${search.length}');
    print('Mode: ${settings.systemMode}');
  } on MegahardApiException catch (e) {
    print('API failure ${e.statusCode}: ${e.errorCode} (${e.message})');
  } finally {
    api.dispose();
  }
}
```


## Refresh strategy (guest + admin)

- Guest app polls queue + settings every **8 seconds** (`ConnectedController.pollInterval`).
- Admin dashboard polls moderation data every **7 seconds** using `setInterval` in `admin.html`.
- Both UIs include manual refresh controls.
- Overlap prevention:
  - Guest: in-flight refresh is guarded with `_refreshFuture` + `refreshInProgress`.
  - Admin: guarded with `refreshInFlight` flag and disabled manual refresh button.

Assumptions for queue consistency:

- `GET /queue` may include both `playing` and `approved` items.
- Client-side display treats `playing` as now playing and filters `upNext` to `approved` entries (excluding any accidental request-id overlap with playing).


## Nickname + fairness controls (lightweight identity)

- Guests choose a local nickname in the Flutter app; nickname is stored locally (`shared_preferences`) and sent as `nickname` on each submission.
- Backend stores nickname per request (`guest_nickname`) and uses it for fairness checks.
- Added fairness rules:
  - `guest_cooldown_minutes` (0 disables cooldown)
  - `max_active_requests_per_guest`
- Fairness is enforced centrally in the rule engine and returns explicit rejection reasons (`guest_cooldown_active`, `guest_active_request_cap_reached`).

Limitations:

- Nickname is room-local convenience identity, not an authenticated security boundary.
- Guests can change nickname client-side; host moderation + server rules remain the protection mechanism.


## Join URL + QR onboarding

Join URL format:

- Direct server URL: `http://<host>:<port>`
- Share wrapper URL: `megahard://join?server=<urlencoded_direct_server_url>`

How QR flow works:

- Admin UI shows the current join URL and renders a QR image for the wrapper URL.
- Guests can paste either the wrapper URL or direct URL into Flutter connection input.
- Flutter extracts/normalizes the server base URL, then still performs health/readiness checks before entering guest mode.

Limitations/assumptions:

- Intended for LAN/room usage first.
- If host LAN IP changes, previously shared join URLs may break.
- For reverse proxy/custom host setups, set `public_join_base_url` in admin settings.
- Wrapper URL is convenience-only, not authentication.
