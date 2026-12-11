"""Adaptive RMS Voice Activity Detector with echo-resistant barge-in and fast turn-end detection."""

from dataclasses import dataclass

from app.telephony.audio_codec import compute_pcm16_rms, mulaw_to_pcm16


@dataclass
class VADDecision:
    is_speech: bool
    speech_started: bool
    speech_ended: bool
    rms: float
    threshold: float


class AdaptiveEnergyVAD:
    """
    Frame-by-frame VAD operating on 20ms 8kHz mu-law frames.
    Uses a stricter onset threshold while AI audio is playing to reject phone speaker echo,
    and a tight hangover (~280ms) to trigger fast STT flush when the caller finishes speaking.
    """

    def __init__(
        self,
        min_speech_rms: float = 150.0,
        barge_in_min_rms: float = 400.0,
        noise_multiplier: float = 1.0,
        barge_in_multiplier: float = 2.0,
        onset_frames: int = 3,
        barge_in_onset_frames: int = 3,
        hangover_frames: int = 14,
    ):
        self.min_speech_rms = min_speech_rms
        self.barge_in_min_rms = barge_in_min_rms
        self.noise_multiplier = noise_multiplier
        self.barge_in_multiplier = barge_in_multiplier
        self.onset_frames = onset_frames
        self.barge_in_onset_frames = barge_in_onset_frames
        self.hangover_frames = hangover_frames

        self.noise_floor: float = 150.0
        self.in_speech: bool = False
        self._speech_streak: int = 0
        self._silence_streak: int = 0

    def process_mulaw_frame(self, mulaw_bytes: bytes, is_ai_speaking: bool = False) -> VADDecision:
        pcm = mulaw_to_pcm16(mulaw_bytes)
        return self.process_pcm16_frame(pcm, is_ai_speaking=is_ai_speaking)

    def process_pcm16_frame(self, pcm_bytes: bytes, is_ai_speaking: bool = False) -> VADDecision:
        rms = compute_pcm16_rms(pcm_bytes)
        if is_ai_speaking and not self.in_speech:
            threshold = max(self.barge_in_min_rms, self.noise_floor * self.barge_in_multiplier)
            needed_onset = self.barge_in_onset_frames
        else:
            threshold = max(self.min_speech_rms, self.noise_floor * self.noise_multiplier)
            needed_onset = self.onset_frames

        frame_active = rms >= threshold
        speech_started = False
        speech_ended = False

        if frame_active:
            self._speech_streak += 1
            self._silence_streak = 0
            if not self.in_speech and self._speech_streak >= needed_onset:
                self.in_speech = True
                speech_started = True
        else:
            if not is_ai_speaking:
                self.noise_floor = 0.95 * self.noise_floor + 0.05 * min(rms, self.min_speech_rms)
            self._speech_streak = 0
            if self.in_speech:
                self._silence_streak += 1
                if self._silence_streak >= self.hangover_frames:
                    self.in_speech = False
                    self._silence_streak = 0
                    speech_ended = True

        return VADDecision(
            is_speech=self.in_speech,
            speech_started=speech_started,
            speech_ended=speech_ended,
            rms=rms,
            threshold=threshold,
        )
