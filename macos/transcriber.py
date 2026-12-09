"""Speech-to-text transcription wrapper around mlx-whisper."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Dict, Optional, Tuple

import mlx_whisper
import numpy as np

import config

logger = logging.getLogger("localflow.transcriber")


_HALLUCINATION_PHRASES = {
    "thank you",
    "thank you.",
    "thanks for watching",
    "thanks for watching.",
    "thank you for watching",
    "thank you for watching.",
    "subscribe",
    "subscribe.",
    "you",
    "you.",
    "bye",
    "bye.",
    "...",
    "[music]",
    "(music)",
}


def _is_hallucination(result: Dict[str, Any], text: str, duration_s: float) -> bool:
    """Detect common Whisper silence/noise hallucinations using segment probabilities."""
    if not text:
        return True

    segments = result.get("segments") or []
    avg_no_speech = 0.0
    if segments:
        probs = [float(seg.get("no_speech_prob", 0.0)) for seg in segments]
        avg_no_speech = sum(probs) / float(len(probs))
        if all(p >= 0.80 for p in probs):
            logger.info("Filtered silence hallucination (all segments no_speech_prob >= 0.80): %r", text)
            return True

    normalized = text.strip().lower()
    if normalized in _HALLUCINATION_PHRASES and (duration_s < 2.0 or avg_no_speech >= 0.50):
        logger.info(
            "Filtered known phantom Whisper phrase %r (duration=%.2fs, no_speech=%.2f).",
            text,
            duration_s,
            avg_no_speech,
        )
        return True
    return False


class WhisperTranscriber:
    """Manages loading and inference for mlx-community/whisper-large-v3-mlx."""

    def __init__(
        self,
        model_repo: str = config.WHISPER_MODEL,
        initial_prompt: str = config.INITIAL_PROMPT,
        condition_on_previous_text: bool = config.CONDITION_ON_PREVIOUS_TEXT,
        language: Optional[str] = config.WHISPER_LANGUAGE,
    ) -> None:
        self.model_repo = model_repo
        self.initial_prompt = initial_prompt
        self.condition_on_previous_text = condition_on_previous_text
        self.language = language

        self._lock = threading.Lock()
        self._loaded = False

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def _build_kwargs(self) -> Dict[str, Any]:
        kwargs: Dict[str, Any] = {
            "path_or_hf_repo": self.model_repo,
            "condition_on_previous_text": self.condition_on_previous_text,
            "initial_prompt": self.initial_prompt,
            "temperature": (0.0, 0.2),
            "no_speech_threshold": 0.55,
            "verbose": False,
        }
        if self.language:
            kwargs["language"] = self.language
        return kwargs

    def preload(self) -> float:
        """Download (if needed) and preload Whisper weights into unified memory."""
        logger.info("Preloading Whisper model %r...", self.model_repo)
        t0 = time.perf_counter()
        dummy_audio = np.zeros(config.SAMPLE_RATE // 2, dtype=np.float32)
        with self._lock:
            mlx_whisper.transcribe(dummy_audio, **self._build_kwargs())
            self._loaded = True
        elapsed = time.perf_counter() - t0
        logger.info("Whisper model ready in %.2fs.", elapsed)
        return elapsed

    def transcribe(self, audio: np.ndarray) -> Tuple[str, float]:
        """Transcribe a 16kHz mono float32 numpy array and return (text, latency_s)."""
        if audio.dtype != np.float32:
            audio = audio.astype(np.float32)
        if audio.ndim > 1:
            audio = audio.reshape(-1)

        duration_s = audio.size / float(config.SAMPLE_RATE)
        t0 = time.perf_counter()
        with self._lock:
            result = mlx_whisper.transcribe(audio, **self._build_kwargs())
            self._loaded = True
        elapsed = time.perf_counter() - t0

        text = (result.get("text") or "").strip()
        if _is_hallucination(result, text, duration_s):
            return "", elapsed

        logger.info("Whisper transcribed %d chars in %.2fs.", len(text), elapsed)
        return text, elapsed
