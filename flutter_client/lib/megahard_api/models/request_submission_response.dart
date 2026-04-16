import 'request_state.dart';

class SubmittedRequest {
  final int? requestId;
  final String? trackId;
  final String artistName;
  final String songName;
  final RequestState state;
  final String? rejectionReason;
  final String? guestNickname;

  const SubmittedRequest({
    required this.requestId,
    required this.trackId,
    required this.artistName,
    required this.songName,
    required this.state,
    required this.rejectionReason,
    required this.guestNickname,
  });

  factory SubmittedRequest.fromJson(Map<String, dynamic> json) {
    return SubmittedRequest(
      requestId: json['request_id'] as int?,
      trackId: json['track_id'] as String?,
      artistName: json['artist_name'] as String? ?? '',
      songName: json['song_name'] as String? ?? '',
      state: RequestState.fromString(json['state'] as String?),
      rejectionReason: json['rejection_reason'] as String?,
      guestNickname: json['guest_nickname'] as String?,
    );
  }
}

class RequestSubmissionResponse {
  final bool success;
  final SubmittedRequest request;

  const RequestSubmissionResponse({
    required this.success,
    required this.request,
  });

  factory RequestSubmissionResponse.fromJson(Map<String, dynamic> json) {
    return RequestSubmissionResponse(
      success: json['success'] as bool? ?? false,
      request: SubmittedRequest.fromJson(
        json['request'] as Map<String, dynamic>? ?? const {},
      ),
    );
  }
}
