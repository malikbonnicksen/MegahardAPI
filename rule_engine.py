from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


@dataclass
class RuleEvaluation:
    allowed: bool
    reason: str | None = None
    message: str | None = None


class RuleEngine:
    def evaluate_submission(self, track, genre, rules, all_requests_snapshot, guest_nickname):
        artist = (track.get("artists") or [{}])[0].get("name", "").strip().lower()
        genre_normalized = (genre or "Unknown").strip().lower()
        guest_name = (guest_nickname or "anonymous").strip().lower()

        allowed_artists = {a.strip().lower() for a in rules.get("allowed_artists", []) if a.strip()}
        blocked_artists = {a.strip().lower() for a in rules.get("blocked_artists", []) if a.strip()}
        allowed_genres = {g.strip().lower() for g in rules.get("allowed_genres", []) if g.strip()}
        blocked_genres = {g.strip().lower() for g in rules.get("blocked_genres", []) if g.strip()}
        duplicate_prevention = bool(rules.get("duplicate_prevention", True))
        max_approved_queue_length = int(rules.get("max_approved_queue_length", 50))
        guest_cooldown_minutes = int(rules.get("guest_cooldown_minutes", 0))
        max_active_requests_per_guest = int(rules.get("max_active_requests_per_guest", 2))

        if artist and artist in blocked_artists:
            return RuleEvaluation(False, "artist_blocked")

        if allowed_artists and artist and artist not in allowed_artists:
            return RuleEvaluation(False, "artist_not_allowed")

        if genre_normalized != "unknown" and genre_normalized in blocked_genres:
            return RuleEvaluation(False, "genre_blocked")

        if allowed_genres and genre_normalized != "unknown" and genre_normalized not in allowed_genres:
            return RuleEvaluation(False, "genre_not_allowed")

        active_requests = [
            item for item in all_requests_snapshot
            if item.get("state") in {"pending", "approved", "playing"}
        ]

        if duplicate_prevention:
            active_track_ids = {item["track_id"] for item in active_requests}
            if track.get("id") in active_track_ids:
                return RuleEvaluation(False, "duplicate_request")

        approved_count = sum(1 for item in all_requests_snapshot if item.get("state") == "approved")
        if approved_count >= max_approved_queue_length:
            return RuleEvaluation(False, "approved_queue_full")

        if max_active_requests_per_guest > 0:
            guest_active = sum(
                1
                for item in active_requests
                if (item.get("guest_nickname") or item.get("requested_by") or "").strip().lower() == guest_name
            )
            if guest_active >= max_active_requests_per_guest:
                return RuleEvaluation(
                    False,
                    "guest_active_request_cap_reached",
                    f"You already have {guest_active} active requests."
                )

        if guest_cooldown_minutes > 0:
            latest_time = None
            for item in all_requests_snapshot:
                item_guest = (item.get("guest_nickname") or item.get("requested_by") or "").strip().lower()
                if item_guest != guest_name:
                    continue
                parsed = self._parse_timestamp(item.get("requested_at"))
                if parsed and (latest_time is None or parsed > latest_time):
                    latest_time = parsed

            if latest_time:
                next_allowed = latest_time + timedelta(minutes=guest_cooldown_minutes)
                now = datetime.now(timezone.utc)
                if next_allowed > now:
                    remaining_minutes = max(1, int((next_allowed - now).total_seconds() // 60) + 1)
                    return RuleEvaluation(
                        False,
                        "guest_cooldown_active",
                        f"Please wait about {remaining_minutes} more minute(s) before requesting again."
                    )

        return RuleEvaluation(True)

    def _parse_timestamp(self, value):
        if not value:
            return None
        try:
            # SQLite CURRENT_TIMESTAMP format: YYYY-MM-DD HH:MM:SS
            dt = datetime.strptime(str(value), "%Y-%m-%d %H:%M:%S")
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
