"""Audio codec conversion (G.711 mu-law <-> PCM16), resampling, WAV handling, and RMS calculation."""

import io
import math
import struct
import wave
from typing import List, Tuple

import numpy as np

# ITU-T G.711 mu-law constants
_MULAW_BIAS = 0x84
_MULAW_CLIP = 32635
_EXP_LUT = [
    0, 0, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 3, 3, 3, 3,
    4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4,
    5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5,
    5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5,
    6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6,
    6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6,
    6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6,
    6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6,
    7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7,
    7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7,
    7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7,
    7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7,
    7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7,
    7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7,
    7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7,
    7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7,
]


def _build_mulaw_decode_table() -> np.ndarray:
    table = np.zeros(256, dtype=np.int16)
    for byte_val in range(256):
        mu = ~byte_val & 0xFF
        sign = mu & 0x80
        exponent = (mu >> 4) & 0x07
        mantissa = mu & 0x0F
        sample = ((mantissa << 3) + _MULAW_BIAS) << exponent
        sample -= _MULAW_BIAS
        table[byte_val] = -sample if sign else sample
    return table


_MULAW_DECODE_TABLE = _build_mulaw_decode_table()


def mulaw_to_pcm16(mulaw_bytes: bytes) -> bytes:
    """Decode G.711 mu-law bytes to little-endian signed 16-bit PCM bytes."""
    if not mulaw_bytes:
        return b""
    idx = np.frombuffer(mulaw_bytes, dtype=np.uint8)
    pcm = _MULAW_DECODE_TABLE[idx]
    return pcm.astype("<i2").tobytes()


def pcm16_to_mulaw(pcm_bytes: bytes) -> bytes:
    """Encode little-endian signed 16-bit PCM bytes into G.711 mu-law bytes."""
    if not pcm_bytes:
        return b""
    usable_len = len(pcm_bytes) - (len(pcm_bytes) % 2)
    if usable_len == 0:
        return b""
    samples = np.frombuffer(pcm_bytes[:usable_len], dtype="<i2").astype(np.int32)
    out = bytearray(len(samples))
    for i, sample in enumerate(samples):
        sign = 0
        if sample < 0:
            sign = 0x80
            sample = -sample
        if sample > _MULAW_CLIP:
            sample = _MULAW_CLIP
        sample += _MULAW_BIAS
        exponent = _EXP_LUT[(sample >> 7) & 0xFF]
        mantissa = (sample >> (exponent + 3)) & 0x0F
        out[i] = (~(sign | (exponent << 4) | mantissa)) & 0xFF
    return bytes(out)


def resample_pcm16(pcm_bytes: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Resample mono signed 16-bit PCM bytes between sample rates using linear interpolation."""
    if not pcm_bytes or src_rate == dst_rate:
        return pcm_bytes
    usable_len = len(pcm_bytes) - (len(pcm_bytes) % 2)
    if usable_len == 0:
        return b""
    samples = np.frombuffer(pcm_bytes[:usable_len], dtype="<i2").astype(np.float32)
    if len(samples) == 0:
        return b""
    new_length = max(1, int(round(len(samples) * dst_rate / src_rate)))
    x_old = np.linspace(0.0, 1.0, num=len(samples), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=new_length, endpoint=False)
    resampled = np.interp(x_new, x_old, samples)
    clipped = np.clip(np.rint(resampled), -32768, 32767).astype("<i2")
    return clipped.tobytes()


def mulaw_8k_to_pcm16_16k(mulaw_bytes: bytes) -> bytes:
    """Convert Plivo 8kHz G.711 mu-law payload to 16kHz signed 16-bit PCM for STT."""
    pcm_8k = mulaw_to_pcm16(mulaw_bytes)
    return resample_pcm16(pcm_8k, 8000, 16000)


def pcm16_to_mulaw_8k(pcm_bytes: bytes, src_rate: int) -> bytes:
    """Convert PCM16 audio at arbitrary sample rate to 8kHz G.711 mu-law for Plivo playAudio."""
    pcm_8k = resample_pcm16(pcm_bytes, src_rate, 8000)
    return pcm16_to_mulaw(pcm_8k)


def strip_wav_header_if_present(audio_bytes: bytes) -> Tuple[bytes, int]:
    """Detect RIFF/WAVE header, returning (raw_pcm_bytes, sample_rate); default rate 8000 if raw."""
    if len(audio_bytes) >= 44 and audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE":
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            rate = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
            return frames, rate
    return audio_bytes, 8000


def pcm16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = 16000) -> bytes:
    """Wrap mono 16-bit PCM bytes in a standard RIFF/WAVE header."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def compute_pcm16_rms(pcm_bytes: bytes) -> float:
    """Calculate normalized RMS energy [0.0, 32768.0] for signed 16-bit PCM bytes."""
    usable_len = len(pcm_bytes) - (len(pcm_bytes) % 2)
    if usable_len <= 0:
        return 0.0
    samples = np.frombuffer(pcm_bytes[:usable_len], dtype="<i2").astype(np.float64)
    if len(samples) == 0:
        return 0.0
    return float(math.sqrt(float(np.mean(samples * samples))))


def chunk_bytes(data: bytes, chunk_size: int = 160) -> List[bytes]:
    """Split raw audio bytes into fixed-size frames (160 bytes = 20ms at 8kHz mu-law)."""
    if not data:
        return []
    return [data[i : i + chunk_size] for i in range(0, len(data), chunk_size)]
