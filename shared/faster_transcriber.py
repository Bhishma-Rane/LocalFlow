"""Cross-platform Whisper engine using faster-whisper (Windows & Linux, CUDA or CPU)."""

from __future__ import annotations

import logging
import threading
import time
from typing import Optional, Tuple

from faster_whisper import WhisperModel
import numpy as np

from shared import core_config as config

logger = logging.getLogger("localflow.faster_transcriber")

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


def _detect_device_and_compute() -> Tuple[str, str]:
    """Select CUDA float16 when a compatible GPU is available, otherwise CPU int8."""
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda", "float16"
    except Exception:
        pass
    return "cpu", "int8"


def _is_hallucination(avg_no_speech: float, all_silent: bool, text: str, duration_s: float) -> bool:
    if not text:
        return True
    if all_silent:
        logger.info("Filtered silence hallucination (all segments no_speech_prob >= 0.80): %r", text)
        return True
    if text.strip().lower() in _HALLUCINATION_PHRASES and (duration_s < 2.0 or avg_no_speech >= 0.50):
        logger.info("Filtered phantom Whisper phrase %r (duration=%.2fs).", text, duration_s)
        return True
    return False


class FasterWhisperTranscriber:
    """Thread-safe wrapper around faster_whisper.WhisperModel for Windows and Linux."""

    def __init__(
        self,
        model_repo: str = config.FASTER_WHISPER_MODEL,
        initial_prompt: str = config.INITIAL_PROMPT,
        condition_on_previous_text: bool = config.CONDITION_ON_PREVIOUS_TEXT,
        language: Optional[str] = config.WHISPER_LANGUAGE,
    ) -> None:
        self.model_repo = model_repo
        self.initial_prompt = initial_prompt
        self.condition_on_previous_text = condition_on_previous_text
        self.language = language

        self._lock = threading.Lock()
        self._model: Optional[WhisperModel] = None
        self._loaded_model_repo: Optional[str] = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None and self._loaded_model_repo == self.model_repo

    def _ensure_model(self) -> WhisperModel:
        if self._model is None or self._loaded_model_repo != self.model_repo:
            device, compute_type = _detect_device_and_compute()
            logger.info(
                "Loading faster-whisper model %r on %s (%s)...",
                self.model_repo,
                device,
                compute_type,
            )
            self._model = WhisperModel(
                self.model_repo,
                device=device,
                compute_type=compute_type,
            )
            self._loaded_model_repo = self.model_repo
        return self._model

    def preload(self) -> float:
        """Download (if needed) and load Whisper weights into memory."""
        t0 = time.perf_counter()
        with self._lock:
            self._ensure_model()
        elapsed = time.perf_counter() - t0
        logger.info("faster-whisper model ready in %.2fs.", elapsed)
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
            model = self._ensure_model()
            segments_iter, _info = model.transcribe(
                audio,
                language=self.language,
                initial_prompt=self.initial_prompt,
                condition_on_previous_text=self.condition_on_previous_text,
                temperature=[0.0, 0.2],
                no_speech_threshold=0.55,
                vad_filter=True,
            )
            segments = list(segments_iter)
        elapsed = time.perf_counter() - t0

        text = " ".join((seg.text or "").strip() for seg in segments).strip()
        probs = [float(getattr(seg, "no_speech_prob", 0.0)) for seg in segments]
        avg_no_speech = sum(probs) / float(len(probs)) if probs else 0.0
        all_silent = bool(probs) and all(p >= 0.80 for p in probs)

        if _is_hallucination(avg_no_speech, all_silent, text, duration_s):
            return "", elapsed

        logger.info("faster-whisper transcribed %d chars in %.2fs.", len(text), elapsed)
        return text, elapsed
