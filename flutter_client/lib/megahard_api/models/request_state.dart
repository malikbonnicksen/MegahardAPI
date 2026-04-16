enum RequestState {
  pending,
  approved,
  rejected,
  playing,
  played,
  unknown;

  static RequestState fromString(String? value) {
    switch (value) {
      case 'pending':
        return RequestState.pending;
      case 'approved':
        return RequestState.approved;
      case 'rejected':
        return RequestState.rejected;
      case 'playing':
        return RequestState.playing;
      case 'played':
        return RequestState.played;
      default:
        return RequestState.unknown;
    }
  }
}
