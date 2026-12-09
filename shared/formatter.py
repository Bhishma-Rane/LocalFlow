"""Cross-platform context-aware text formatting and Highlight-to-Edit via local Ollama."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Optional

import requests

from shared import core_config as config

logger = logging.getLogger("localflow.formatter")


@dataclass(frozen=True)
class FormatResult:
    """Result of an Ollama formatting or editing call."""

    text: str
    latency_s: float
    used_llm: bool
    error: Optional[str] = None


def build_dictation_system_prompt(app_category: str) -> str:
    """Combine base dictation rules with the active app category addendum."""
    addendum = config.CATEGORY_PROMPT_ADDENDA.get(
        app_category,
        config.CATEGORY_PROMPT_ADDENDA["notes"],
    )
    return f"{config.BASE_DICTATION_RULES}\n\n{addendum}"


def build_dictation_user_prompt(raw_text: str, app_category: str, app_name: str) -> str:
    """Construct the user prompt containing active window metadata and raw transcript."""
    return (
        f"Format this dictation transcript for {app_name} ({app_category} mode):\n"
        f"<transcript>\n{raw_text}\n</transcript>"
    )


def build_edit_user_prompt(selected_text: str, instruction: str, app_category: str, app_name: str) -> str:
    """Construct the Highlight-to-Edit prompt with selected text and spoken instruction."""
    return (
        f"Active application: {app_name} (category: {app_category})\n\n"
        f"<selected_text>\n{selected_text}\n</selected_text>\n\n"
        f"<spoken_instruction>\n{instruction}\n</spoken_instruction>"
    )


def _sanitize_output(output: str, source_text: str) -> str:
    """Remove accidental outer quotes added by the LLM without altering real content."""
    cleaned = output.strip()
    if len(cleaned) >= 2 and (
        (cleaned[0] == '"' and cleaned[-1] == '"')
        or (cleaned[0] == "'" and cleaned[-1] == "'")
    ):
        src = source_text.strip()
        if not (src.startswith(cleaned[0]) and src.endswith(cleaned[-1])):
            cleaned = cleaned[1:-1].strip()
    return cleaned


class TextFormatter:
    """Client for local Ollama text cleanup and Highlight-to-Edit rewriting."""

    def __init__(
        self,
        ollama_url: str = config.OLLAMA_URL,
        model: str = config.OLLAMA_MODEL,
        temperature: float = config.OLLAMA_TEMPERATURE,
        keep_alive: str = config.OLLAMA_KEEP_ALIVE,
        timeout_seconds: int = config.OLLAMA_TIMEOUT_SECONDS,
    ) -> None:
        self.ollama_url = ollama_url
        self.model = model
        self.temperature = temperature
        self.keep_alive = keep_alive
        self.timeout_seconds = timeout_seconds
        self._session = requests.Session()

    def _generate(self, system_prompt: str, user_prompt: str) -> str:
        payload = {
            "model": self.model,
            "system": system_prompt,
            "prompt": user_prompt,
            "stream": False,
            "keep_alive": self.keep_alive,
            "options": {
                "temperature": self.temperature,
            },
        }
        response = self._session.post(
            self.ollama_url,
            json=payload,
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        data = response.json()
        return (data.get("response") or "").strip()

    def warmup(self) -> bool:
        """Ping Ollama to load and pin the model in unified memory."""
        logger.info("Warming up Ollama model %r at %s...", self.model, self.ollama_url)
        t0 = time.perf_counter()
        try:
            payload = {
                "model": self.model,
                "prompt": "Ready.",
                "stream": False,
                "keep_alive": self.keep_alive,
                "options": {"temperature": self.temperature, "num_predict": 1},
            }
            resp = self._session.post(self.ollama_url, json=payload, timeout=30)
            resp.raise_for_status()
            logger.info("Ollama model %r pinned in %.2fs.", self.model, time.perf_counter() - t0)
            return True
        except Exception as exc:
            logger.warning("Ollama warmup skipped (%s). Will fall back to raw transcript if offline.", exc)
            return False

    def format_dictation(
        self,
        raw_text: str,
        app_category: str = "notes",
        app_name: str = "Unknown",
    ) -> FormatResult:
        """Clean and format a raw Whisper transcript using local Ollama."""
        raw_clean = raw_text.strip()
        if not raw_clean:
            return FormatResult(text="", latency_s=0.0, used_llm=False)

        system_prompt = build_dictation_system_prompt(app_category)
        user_prompt = build_dictation_user_prompt(raw_clean, app_category, app_name)

        t0 = time.perf_counter()
        try:
            llm_output = self._generate(system_prompt, user_prompt)
            elapsed = time.perf_counter() - t0
            sanitized = _sanitize_output(llm_output, raw_clean)
            if not sanitized:
                logger.warning("Ollama returned empty text; falling back to raw transcript.")
                return FormatResult(
                    text=raw_clean,
                    latency_s=elapsed,
                    used_llm=False,
                    error="empty_llm_response",
                )
            logger.info("Ollama formatted dictation in %.2fs (%s).", elapsed, app_category)
            return FormatResult(text=sanitized, latency_s=elapsed, used_llm=True)
        except Exception as exc:
            elapsed = time.perf_counter() - t0
            logger.warning("Ollama unreachable/failed (%s); falling back to raw transcript.", exc)
            return FormatResult(
                text=raw_clean,
                latency_s=elapsed,
                used_llm=False,
                error=str(exc),
            )

    def format_edit(
        self,
        selected_text: str,
        instruction: str,
        app_category: str = "notes",
        app_name: str = "Unknown",
    ) -> FormatResult:
        """Rewrite selected_text according to the spoken instruction via local Ollama."""
        instruction_clean = instruction.strip()
        if not instruction_clean:
            return FormatResult(text=selected_text, latency_s=0.0, used_llm=False, error="empty_instruction")

        user_prompt = build_edit_user_prompt(selected_text, instruction_clean, app_category, app_name)

        t0 = time.perf_counter()
        try:
            llm_output = self._generate(config.EDIT_SYSTEM_PROMPT, user_prompt)
            elapsed = time.perf_counter() - t0
            sanitized = _sanitize_output(llm_output, selected_text)
            if not sanitized:
                logger.warning("Ollama returned empty edit output; preserving original selection.")
                return FormatResult(
                    text=selected_text,
                    latency_s=elapsed,
                    used_llm=False,
                    error="empty_llm_response",
                )
            logger.info("Ollama applied Highlight-to-Edit in %.2fs.", elapsed)
            return FormatResult(text=sanitized, latency_s=elapsed, used_llm=True)
        except Exception as exc:
            elapsed = time.perf_counter() - t0
            logger.error("Ollama edit failed (%s); preserving original selection.", exc)
            return FormatResult(
                text=selected_text,
                latency_s=elapsed,
                used_llm=False,
                error=str(exc),
            )
