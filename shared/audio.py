"""Cross-platform in-memory 16kHz mono float32 microphone capture and noise reduction."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np
import sounddevice as sd

from shared import core_config as config

logger = logging.getLogger("localflow.audio")


@dataclass(frozen=True)
class AudioCaptureResult:
    """Result returned when microphone recording stops."""

    audio: Optional[np.ndarray]
    duration: float
    rms: float
    skip_reason: Optional[str] = None


class AudioRecorder:
    """Thread-safe in-memory audio recorder backed by sounddevice.InputStream."""

    def __init__(
        self,
        sample_rate: int = config.SAMPLE_RATE,
        channels: int = config.CHANNELS,
        dtype: str = config.DTYPE,
        min_duration: float = config.MIN_RECORDING_SECONDS,
        silence_rms_threshold: float = config.SILENCE_RMS_THRESHOLD,
        bar_count: int = config.HUD_BAR_COUNT,
    ) -> None:
        self.sample_rate = sample_rate
        self.channels = channels
        self.dtype = dtype
        self.min_duration = min_duration
        self.silence_rms_threshold = silence_rms_threshold
        self.bar_count = bar_count

        self._lock = threading.Lock()
        self._levels_lock = threading.Lock()
        self._chunks: List[np.ndarray] = []
        self._stream: Optional[sd.InputStream] = None
        self._recording = False
        self._started_at: float = 0.0
        self._live_levels: List[float] = [0.0] * self.bar_count

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._recording

    def get_live_levels(self) -> List[float]:
        """Return a snapshot of current normalized (0.0-1.0) waveform bar levels."""
        with self._levels_lock:
            return list(self._live_levels)

    def _reset_live_levels(self) -> None:
        with self._levels_lock:
            self._live_levels = [0.0] * self.bar_count

    def _compute_waveform_levels(self, mono: np.ndarray) -> List[float]:
        """Compute symmetric, speech-reactive bar heights from an audio frame."""
        if mono.size == 0:
            return [0.0] * self.bar_count

        rms = float(np.sqrt(np.mean(np.square(mono))))
        if rms < 0.0025:
            return [0.0] * self.bar_count
        energy = float(min(1.0, ((rms - 0.0025) / 0.065) ** 0.72))

        half = (self.bar_count + 1) // 2
        if mono.size >= 64:
            windowed = mono * np.hanning(mono.size).astype(np.float32)
            spectrum = np.abs(np.fft.rfft(windowed))
            freqs = np.fft.rfftfreq(mono.size, d=1.0 / float(self.sample_rate))
            mask = (freqs >= 85.0) & (freqs <= 3800.0)
            speech_spec = spectrum[mask] if np.any(mask) else spectrum
            if speech_spec.size >= half:
                bands = np.array_split(speech_spec, half)
                band_vals = np.array([float(np.mean(b)) for b in bands], dtype=np.float32)
                max_val = float(np.max(band_vals))
                if max_val > 1e-6:
                    band_vals = band_vals / max_val
                else:
                    band_vals = np.zeros(half, dtype=np.float32)
            else:
                band_vals = np.ones(half, dtype=np.float32)
        else:
            band_vals = np.ones(half, dtype=np.float32)

        center_weights = np.linspace(1.0, 0.50, half, dtype=np.float32)
        half_heights = np.clip(energy * (0.28 + 0.72 * band_vals) * center_weights, 0.0, 1.0)

        bars = [0.0] * self.bar_count
        center_idx = self.bar_count // 2
        for offset in range(half):
            val = float(half_heights[offset])
            if center_idx - offset >= 0:
                bars[center_idx - offset] = val
            if center_idx + offset < self.bar_count:
                bars[center_idx + offset] = val
        return bars

    def _audio_callback(
        self,
        indata: np.ndarray,
        frames: int,  # noqa: ARG002
        time_info: object,  # noqa: ARG002
        status: sd.CallbackFlags,
    ) -> None:
        if status:
            logger.warning("Audio input stream status: %s", status)
        mono = np.array(indata, dtype=np.float32, copy=True).reshape(-1)
        with self._lock:
            if not self._recording:
                return
            self._chunks.append(mono)
        levels = self._compute_waveform_levels(mono)
        with self._levels_lock:
            self._live_levels = levels

    def start(self) -> None:
        """Open and start the microphone stream into an in-memory buffer."""
        with self._lock:
            if self._recording:
                logger.debug("AudioRecorder.start() called while already recording.")
                return
            self._chunks = []
            self._reset_live_levels()
            self._started_at = time.monotonic()
            stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype=self.dtype,
                callback=self._audio_callback,
            )
            try:
                stream.start()
            except Exception:
                stream.close()
                raise
            self._stream = stream
            self._recording = True
            logger.debug("Microphone stream started (%d Hz, mono, %s).", self.sample_rate, self.dtype)

    def stop(self) -> AudioCaptureResult:
        """Stop recording, validate duration & energy, and return a 1D float32 array."""
        with self._lock:
            if not self._recording:
                return AudioCaptureResult(
                    audio=None,
                    duration=0.0,
                    rms=0.0,
                    skip_reason="not_recording",
                )
            self._recording = False
            stream = self._stream
            self._stream = None
            chunks = self._chunks
            self._chunks = []
            wall_elapsed = time.monotonic() - self._started_at

        self._reset_live_levels()

        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()

        if not chunks:
            return AudioCaptureResult(
                audio=None,
                duration=wall_elapsed,
                rms=0.0,
                skip_reason=f"too_short ({wall_elapsed:.2f}s < {self.min_duration:.2f}s)"
                if wall_elapsed < self.min_duration
                else "no_audio_frames",
            )

        audio = np.concatenate(chunks).astype(np.float32, copy=False)
        audio = np.clip(audio, -1.0, 1.0)
        sample_duration = len(audio) / float(self.sample_rate)
        duration = min(sample_duration, wall_elapsed) if wall_elapsed < self.min_duration else sample_duration

        if duration < self.min_duration:
            logger.info(
                "Ignored short tap (%.2fs < %.2fs minimum).",
                duration,
                self.min_duration,
            )
            return AudioCaptureResult(
                audio=None,
                duration=duration,
                rms=0.0,
                skip_reason=f"too_short ({duration:.2f}s)",
            )

        rms = float(np.sqrt(np.mean(np.square(audio))))
        if rms < self.silence_rms_threshold:
            logger.info(
                "Ignored silent recording (duration=%.2fs, rms=%.5f < %.5f).",
                duration,
                rms,
                self.silence_rms_threshold,
            )
            return AudioCaptureResult(
                audio=None,
                duration=duration,
                rms=rms,
                skip_reason=f"silence (rms={rms:.5f})",
            )

        return AudioCaptureResult(audio=audio, duration=duration, rms=rms)

    def abort(self) -> None:
        """Force-close any active microphone stream during shutdown."""
        with self._lock:
            self._recording = False
            stream = self._stream
            self._stream = None
            self._chunks = []
        self._reset_live_levels()
        if stream is not None:
            try:
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass


def _spectral_denoise(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    """Apply 85Hz high-pass roll-off and adaptive Wiener spectral noise reduction."""
    n_fft = 512
    hop = 256
    if audio.size < n_fft:
        return audio

    win = np.hanning(n_fft).astype(np.float32)
    pad_tail = (hop - (audio.size - n_fft) % hop) % hop
    xp = np.pad(audio, (n_fft // 2, n_fft // 2 + pad_tail))
    n_frames = 1 + (xp.size - n_fft) // hop
    if n_frames < 2:
        return audio

    frames = np.lib.stride_tricks.sliding_window_view(xp, n_fft)[::hop][:n_frames]
    frame_rms = np.sqrt(np.mean(np.square(frames), axis=1))

    spec = np.fft.rfft(frames * win, axis=1)
    mag = np.abs(spec)
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / float(sample_rate))

    hp_mask = np.clip((freqs - 55.0) / 40.0, 0.04, 1.0).astype(np.float32)

    q25 = float(np.percentile(frame_rms, 25))
    speech_ref = float(np.percentile(frame_rms, 85))
    quiet_mask = frame_rms <= max(q25, 1e-7)
    quiet_rms = float(np.mean(frame_rms[quiet_mask])) if np.any(quiet_mask) else q25

    if np.any(quiet_mask) and speech_ref > 1e-6 and quiet_rms < 0.60 * speech_ref:
        noise_floor = np.percentile(mag[quiet_mask], 70, axis=0) * 1.15
        snr_ratio = (noise_floor[None, :] / (mag + 1e-8)) ** 2
        gain = np.maximum(0.08, 1.0 - 1.35 * snr_ratio) * hp_mask[None, :]
    else:
        noise_floor = np.percentile(mag, 10, axis=0)
        snr_ratio = (noise_floor[None, :] / (mag + 1e-8)) ** 2
        gain = np.maximum(0.25, 1.0 - 0.60 * snr_ratio) * hp_mask[None, :]

    if n_frames >= 3:
        smoothed = gain.copy()
        smoothed[1:-1] = 0.25 * gain[:-2] + 0.50 * gain[1:-1] + 0.25 * gain[2:]
        gain = smoothed

    inv = np.fft.irfft(spec * gain, n=n_fft, axis=1).astype(np.float32) * win
    out = np.zeros(xp.size, dtype=np.float32)
    wsum = np.zeros(xp.size, dtype=np.float32)
    win_sq = np.square(win)
    for idx in range(n_frames):
        pos = idx * hop
        out[pos : pos + n_fft] += inv[idx]
        wsum[pos : pos + n_fft] += win_sq

    out = out / np.maximum(wsum, 1e-6)
    return out[n_fft // 2 : n_fft // 2 + audio.size]


def _trim_silence_edges(audio: np.ndarray, sample_rate: int, pad_seconds: float = 0.14) -> np.ndarray:
    """Trim leading and trailing silence while keeping generous word-boundary padding."""
    step = max(1, int(0.02 * sample_rate))
    n_blocks = audio.size // step
    if n_blocks < 10:
        return audio

    trimmed_view = audio[: n_blocks * step].reshape(n_blocks, step)
    block_rms = np.sqrt(np.mean(np.square(trimmed_view), axis=1))
    peak_rms = float(np.max(block_rms))
    if peak_rms <= 1e-6:
        return audio

    threshold = max(0.003, 0.10 * peak_rms)
    active = np.flatnonzero(block_rms >= threshold)
    if active.size == 0:
        return audio

    pad_blocks = int(pad_seconds / 0.02)
    start_idx = max(0, (int(active[0]) - pad_blocks) * step)
    end_idx = min(audio.size, (int(active[-1]) + 1 + pad_blocks) * step)
    if end_idx - start_idx < int(0.25 * sample_rate):
        return audio
    return audio[start_idx:end_idx]


def preprocess_audio(
    audio: np.ndarray,
    sample_rate: int = config.SAMPLE_RATE,
    denoise: bool = True,
) -> Tuple[np.ndarray, float]:
    """
    Clean microphone audio prior to Whisper inference:
    1. Remove DC offset.
    2. Optional 85Hz high-pass + adaptive spectral noise reduction.
    3. Trim leading/trailing dead silence (prevents hallucinated tails).
    4. Normalize active vocal loudness toward -18 dBFS with soft peak limiting.
    """
    t0 = time.perf_counter()
    if audio.size == 0:
        return audio, 0.0

    x = np.array(audio, dtype=np.float32, copy=True).reshape(-1)
    x = x - float(np.mean(x))

    if denoise:
        x = _spectral_denoise(x, sample_rate)

    x = _trim_silence_edges(x, sample_rate)

    abs_x = np.abs(x)
    active_thresh = float(np.percentile(abs_x, 30))
    active_samples = x[abs_x >= active_thresh]
    active_rms = float(np.sqrt(np.mean(np.square(active_samples)))) if active_samples.size > 0 else 0.0
    if active_rms > 1e-5:
        gain = min(6.0, 0.12 / active_rms)
        x = x * gain

    over = np.abs(x) > 0.85
    if np.any(over):
        x[over] = np.sign(x[over]) * (0.85 + 0.13 * np.tanh((np.abs(x[over]) - 0.85) / 0.15))

    x = np.clip(np.nan_to_num(x, nan=0.0, posinf=0.98, neginf=-0.98), -0.98, 0.98).astype(np.float32)
    elapsed = time.perf_counter() - t0
    logger.debug("Preprocessed %.2fs audio in %.1f ms (denoise=%s).", x.size / float(sample_rate), elapsed * 1000.0, denoise)
    return x, elapsed
