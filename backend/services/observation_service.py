from datetime import datetime, timezone
from typing import Dict, List
from schemas.interview import WebcamObservationEvent, WebcamObservationSummary


def aggregate_observations(
    consent_given: bool,
    existing_events: List[WebcamObservationEvent],
    new_events: List[WebcamObservationEvent],
) -> WebcamObservationSummary:
    """Aggregate timestamped MediaPipe events into strictly neutral, non-scored observations."""
    combined = (existing_events + new_events)[-200:]
    total = len(combined)

    if not consent_given or total == 0:
        return WebcamObservationSummary(
            consent_given=consent_given,
            total_samples=total,
            face_detected_ratio=None,
            head_turns_count=0,
            gaze_distribution={},
            neutral_observations=(
                ["Webcam observation was declined or not enabled by the candidate."]
                if not consent_given
                else []
            ),
            events=combined,
            updated_at=datetime.now(timezone.utc).isoformat(),
        )

    face_detected_count = sum(1 for e in combined if e.face_detected)
    face_ratio = round(face_detected_count / total, 2)

    gaze_dist: Dict[str, int] = {}
    head_turns = 0
    prev_orientation = None
    for ev in combined:
        gaze_dist[ev.gaze_category] = gaze_dist.get(ev.gaze_category, 0) + 1
        if (
            prev_orientation == "center"
            and ev.head_orientation not in ("center", "unknown")
        ):
            head_turns += 1
        if ev.head_orientation != "unknown":
            prev_orientation = ev.head_orientation

    observations: List[str] = [
        f"Face detected during {round(face_ratio * 100)}% of sampled intervals ({face_detected_count}/{total})."
    ]
    if head_turns > 0:
        observations.append(
            f"Head orientation turned away from center {head_turns} time(s) during sampled intervals."
        )
    else:
        observations.append("Head orientation remained primarily centered during sampled intervals.")

    non_unknown_gaze = {k: v for k, v in gaze_dist.items() if k != "unknown" and v > 0}
    if len(non_unknown_gaze) > 1:
        observations.append("Approximate gaze direction varied across categories during the response.")
    elif len(non_unknown_gaze) == 1:
        only_cat = next(iter(non_unknown_gaze))
        observations.append(f"Approximate gaze direction was predominantly '{only_cat}' during sampled intervals.")

    return WebcamObservationSummary(
        consent_given=True,
        total_samples=total,
        face_detected_ratio=face_ratio,
        head_turns_count=head_turns,
        gaze_distribution=gaze_dist,
        neutral_observations=observations,
        events=combined,
        updated_at=datetime.now(timezone.utc).isoformat(),
    )
