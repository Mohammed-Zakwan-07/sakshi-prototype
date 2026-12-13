import re
from typing import Any, Dict, List, Optional
from schemas.interview import SpeechMetrics

FILLER_PATTERN = re.compile(
    r"\b(um+|uh+|er+|ah+|like|you know|basically|actually|literally)\b",
    re.IGNORECASE,
)


def compute_speech_metrics(
    transcript: str,
    duration_seconds: Optional[float],
    segments: List[Dict[str, Any]],
) -> SpeechMetrics:
    """Compute measurable speech characteristics from Whisper output without penalizing accents."""
    words = [w for w in re.findall(r"\b[\w']+\b", transcript or "") if w]
    word_count = len(words)
    filler_word_count = len(FILLER_PATTERN.findall(transcript or ""))

    total_dur = float(duration_seconds or 0.0)
    if total_dur <= 0 and segments:
        last_end = max(float(s.get("end", 0.0) or 0.0) for s in segments)
        total_dur = last_end

    speaking_rate_wpm: Optional[float] = None
    if total_dur >= 1.0 and word_count > 0:
        speaking_rate_wpm = round((word_count / total_dur) * 60.0, 1)

    pause_durations: List[float] = []
    speech_time = 0.0
    prev_end: Optional[float] = None
    logprobs: List[float] = []

    for seg in segments:
        start = float(seg.get("start", 0.0) or 0.0)
        end = float(seg.get("end", 0.0) or 0.0)
        if end > start:
            speech_time += end - start
        if prev_end is not None and start - prev_end > 0.5:
            pause_durations.append(start - prev_end)
        prev_end = max(prev_end or 0.0, end)
        if seg.get("avg_logprob") is not None:
            try:
                logprobs.append(float(seg["avg_logprob"]))
            except (TypeError, ValueError):
                pass

    total_pause = round(sum(pause_durations), 2)
    avg_pause = round(total_pause / len(pause_durations), 2) if pause_durations else 0.0
    speech_ratio = round(min(1.0, speech_time / total_dur), 2) if total_dur > 0 and speech_time > 0 else None

    asr_avg_logprob: Optional[float] = None
    asr_conf_label = "unavailable"
    if logprobs:
        asr_avg_logprob = round(sum(logprobs) / len(logprobs), 3)
        if asr_avg_logprob >= -0.35:
            asr_conf_label = "high"
        elif asr_avg_logprob >= -0.75:
            asr_conf_label = "moderate"
        else:
            asr_conf_label = "low"

    return SpeechMetrics(
        duration_seconds=round(total_dur, 2),
        word_count=word_count,
        speaking_rate_wpm=speaking_rate_wpm,
        pause_count=len(pause_durations),
        total_pause_seconds=total_pause,
        avg_pause_seconds=avg_pause if pause_durations else None,
        filler_word_count=filler_word_count,
        speech_to_audio_ratio=speech_ratio,
        asr_avg_logprob=asr_avg_logprob,
        asr_confidence_label=asr_conf_label,
        pronunciation_status="unavailable",
        pronunciation_note=(
            "Pronunciation scoring is unavailable: Whisper ASR transcription confidence "
            "does not measure phoneme-level pronunciation, and regional or non-native "
            "English accents are never penalized."
        ),
    )
