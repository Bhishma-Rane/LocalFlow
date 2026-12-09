"""Shared Windows & Linux application runner combining pystray, tkinter HUD/Settings, and pynput."""

from __future__ import annotations

import logging
import queue
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from typing import Any, Optional

from PIL import Image, ImageDraw
import pystray
from pynput import keyboard

from shared import core_config as config
from shared.audio import AudioCaptureResult, AudioRecorder, preprocess_audio
from shared.faster_transcriber import FasterWhisperTranscriber
from shared.formatter import FormatResult, TextFormatter
from shared.tk_ui import FloatingHUD, SettingsWindow, TranscriptWindow

logger = logging.getLogger("localflow.desktop")


@dataclass
class TranscriptRecord:
    """Stores metadata and text for the most recent dictation or edit."""

    mode: str
    app_name: str
    app_category: str
    raw_text: str
    final_text: str
    selected_text: Optional[str]
    audio_s: float
    whisper_s: float
    ollama_s: float
    paste_s: float
    total_s: float
    used_llm: bool


def _keys_match(received: object, target: object) -> bool:
    if received == target:
        return True
    rvk = getattr(received, "vk", None)
    if rvk is None and hasattr(received, "value"):
        rvk = getattr(received.value, "vk", None)
    tvk = getattr(target, "vk", None)
    if tvk is None and hasattr(target, "value"):
        tvk = getattr(target.value, "vk", None)
    return rvk is not None and tvk is not None and rvk == tvk


def _make_tray_icon(state: str = "idle") -> Image.Image:
    """Render a crisp 64x64 waveform system tray icon."""
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    bg_color = {
        "recording": (235, 68, 60, 255),
        "loading": (45, 130, 230, 255),
        "processing": (45, 130, 230, 255),
    }.get(state, (32, 36, 45, 255))
    draw.ellipse((4, 4, 60, 60), fill=bg_color)
    heights = [14, 24, 34, 24, 14]
    x = 16
    for bh in heights:
        y1 = (64 - bh) // 2
        draw.rounded_rectangle((x, y1, x + 5, y1 + bh), radius=2, fill=(255, 255, 255, 255))
        x += 7
    return img


class DesktopLocalFlowApp:
    """Cross-platform desktop app for Windows and Linux."""

    def __init__(self, system_io_mod: Any) -> None:
        self.system_io = system_io_mod
        self.settings = config.load_settings()
        self._dictation_hotkey = config.resolve_hotkey(self.settings.dictation_hotkey)
        self._edit_hotkey = config.resolve_hotkey(self.settings.edit_hotkey)

        whisper_lang = (
            None
            if self.settings.whisper_language.lower() in ("", "auto")
            else self.settings.whisper_language
        )
        self.recorder = AudioRecorder(min_duration=self.settings.min_recording_seconds)
        self.transcriber = FasterWhisperTranscriber(
            model_repo=self.settings.whisper_model,
            initial_prompt=config.build_initial_prompt(self.settings.custom_vocabulary),
            language=whisper_lang,
        )
        self.formatter = TextFormatter(
            ollama_url=self.settings.ollama_url,
            model=self.settings.ollama_model,
            temperature=self.settings.ollama_temperature,
            keep_alive=self.settings.ollama_keep_alive,
        )

        self.root = tk.Tk()
        self.root.withdraw()
        self.hud = FloatingHUD(self.root, levels_provider=self.recorder.get_live_levels)
        self.hud.enabled = self.settings.hud_enabled
        self.settings_window = SettingsWindow(self.root, on_apply=self._apply_settings)
        self.transcript_window = TranscriptWindow(self.root, on_copy_text=self._copy_text)

        self._last_record: Optional[TranscriptRecord] = None
        self._ui_queue: queue.Queue[tuple] = queue.Queue()
        self._event_queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self._stop_event = threading.Event()
        self._listener: Optional[keyboard.Listener] = None
        self._tray: Optional[pystray.Icon] = None

        self._active_mode: Optional[str] = None
        self._active_app = self.system_io.ActiveAppInfo("Unknown", "", "notes")
        self._pending_selection: Optional[str] = None
        self._pressed_modes: set[str] = set()
        self._processing_lock = threading.Lock()
        self._is_processing = False

    def _copy_text(self, text: str) -> None:
        self.system_io.copy_text_to_clipboard(text)

    def _ui_set_state(self, hud_state: str, hud_label: str = "LocalFlow") -> None:
        self._ui_queue.put(("hud", hud_state, hud_label))

    def _drain_ui_queue(self) -> None:
        while True:
            try:
                item = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            kind = item[0]
            if kind == "hud":
                _, state, label = item
                if self._tray is not None:
                    try:
                        self._tray.icon = _make_tray_icon(state)
                    except Exception:
                        pass
                if state == "idle":
                    self.hud.minimize()
                elif state == "done":
                    self.hud.flash_done(label)
                else:
                    self.hud.show_state(state, label)
            elif kind == "open_settings":
                self.settings_window.show(self.settings)
            elif kind == "open_transcript":
                rec = self._last_record
                if rec is not None:
                    self.transcript_window.show(
                        mode=rec.mode,
                        app_name=rec.app_name,
                        app_category=rec.app_category,
                        raw_text=rec.raw_text,
                        final_text=rec.final_text,
                        selected_text=rec.selected_text,
                        audio_s=rec.audio_s,
                        whisper_s=rec.whisper_s,
                        ollama_s=rec.ollama_s,
                        paste_s=rec.paste_s,
                        total_s=rec.total_s,
                        used_llm=rec.used_llm,
                    )
            elif kind == "quit":
                self._shutdown()
                return

        if not self._stop_event.is_set():
            self.root.after(40, self._drain_ui_queue)

    def _apply_settings(self, updated: config.AppSettings) -> None:
        self.settings = updated.normalized()
        self._dictation_hotkey = config.resolve_hotkey(self.settings.dictation_hotkey)
        self._edit_hotkey = config.resolve_hotkey(self.settings.edit_hotkey)
        self.hud.enabled = self.settings.hud_enabled
        if not self.hud.enabled:
            self.hud.minimize()
        self.recorder.min_duration = self.settings.min_recording_seconds
        self.transcriber.model_repo = self.settings.whisper_model
        self.transcriber.initial_prompt = config.build_initial_prompt(self.settings.custom_vocabulary)
        self.transcriber.language = (
            None if self.settings.whisper_language.lower() in ("", "auto") else self.settings.whisper_language
        )
        self.formatter.ollama_url = self.settings.ollama_url
        self.formatter.model = self.settings.ollama_model
        self.formatter.temperature = self.settings.ollama_temperature
        self.formatter.keep_alive = self.settings.ollama_keep_alive
        config.save_settings(self.settings)

    def _start_tray(self) -> None:
        menu = pystray.Menu(
            pystray.MenuItem("Settings...", lambda: self._ui_queue.put(("open_settings",))),
            pystray.MenuItem("View Last Transcript", lambda: self._ui_queue.put(("open_transcript",))),
            pystray.MenuItem(
                "Copy Last Transcript",
                lambda: self._last_record and self._copy_text(self._last_record.final_text),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit LocalFlow", lambda: self._ui_queue.put(("quit",))),
        )
        self._tray = pystray.Icon("LocalFlow", _make_tray_icon("loading"), "LocalFlow", menu)
        threading.Thread(target=self._tray.run, name="TrayThread", daemon=True).start()

    def _startup_warmup(self) -> None:
        try:
            self.transcriber.preload()
            self._ui_set_state("loading", "Warming Ollama...")
            self.formatter.warmup()
        except Exception as exc:
            logger.exception("Startup warmup failed: %s", exc)
        finally:
            self._ui_set_state("idle", "")

    def _start_hotkey_listener(self) -> None:
        def _on_press(key: object) -> None:
            if _keys_match(key, self._dictation_hotkey):
                self._event_queue.put(("press", "dictation"))
            elif _keys_match(key, self._edit_hotkey):
                self._event_queue.put(("press", "edit"))

        def _on_release(key: object) -> None:
            if _keys_match(key, self._dictation_hotkey):
                self._event_queue.put(("release", "dictation"))
            elif _keys_match(key, self._edit_hotkey):
                self._event_queue.put(("release", "edit"))

        def _run() -> None:
            with keyboard.Listener(on_press=_on_press, on_release=_on_release) as listener:
                self._listener = listener
                listener.join()

        threading.Thread(target=_run, name="HotkeyListener", daemon=True).start()

    def _controller_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                action, mode = self._event_queue.get(timeout=0.2)
            except queue.Empty:
                continue
            if action == "press":
                if mode in self._pressed_modes:
                    continue
                self._pressed_modes.add(mode)
                self._handle_press(mode)
            elif action == "release":
                self._pressed_modes.discard(mode)
                self._handle_release(mode)

    def _handle_press(self, mode: str) -> None:
        if self._active_mode is not None:
            return
        with self._processing_lock:
            if self._is_processing:
                return

        app_info = self.system_io.get_active_app()
        if self.settings.context_override != "auto":
            app_info = self.system_io.ActiveAppInfo(
                name=app_info.name,
                bundle_id=app_info.bundle_id,
                category=self.settings.context_override,
            )

        selected_text: Optional[str] = None
        if mode == "edit":
            selected_text = self.system_io.capture_selected_text()
            if not selected_text or not selected_text.strip():
                self.system_io.play_sound("error", self.settings.sounds_enabled)
                return

        try:
            self.recorder.start()
        except Exception as exc:
            logger.exception("Microphone start failed: %s", exc)
            self.system_io.play_sound("error", self.settings.sounds_enabled)
            return

        self._active_mode = mode
        self._active_app = app_info
        self._pending_selection = selected_text
        self.system_io.play_sound("start", self.settings.sounds_enabled)
        badge = app_info.name if self.settings.context_override == "auto" else app_info.category.title()
        self._ui_set_state("recording", f"Listening · {badge}" if mode == "dictation" else f"Editing · {app_info.name}")

    def _handle_release(self, mode: str) -> None:
        if self._active_mode != mode:
            return
        active_app = self._active_app
        selected_text = self._pending_selection
        self._active_mode = None
        self._pending_selection = None

        capture = self.recorder.stop()
        if capture.audio is None:
            self._ui_set_state("idle", "")
            return

        self.system_io.play_sound("stop", self.settings.sounds_enabled)
        with self._processing_lock:
            self._is_processing = True

        self._ui_set_state(
            "processing",
            "Cleaning audio..." if self.settings.noise_reduction_enabled else "Transcribing...",
        )
        threading.Thread(
            target=self._process_pipeline,
            args=(mode, capture, active_app, selected_text),
            daemon=True,
        ).start()

    def _process_pipeline(
        self,
        mode: str,
        capture: AudioCaptureResult,
        app_info: Any,
        selected_text: Optional[str],
    ) -> None:
        t0 = time.perf_counter()
        try:
            assert capture.audio is not None
            cleaned, _prep_s = preprocess_audio(capture.audio, denoise=self.settings.noise_reduction_enabled)
            self._ui_set_state("processing", "Transcribing...")
            raw_text, whisper_s = self.transcriber.transcribe(cleaned)
            if not raw_text:
                self.system_io.play_sound("error", self.settings.sounds_enabled)
                self._ui_set_state("idle", "")
                return

            if mode == "edit" and selected_text is not None:
                self._ui_set_state("processing", "Rewriting...")
                fmt = self.formatter.format_edit(selected_text, raw_text, app_info.category, app_info.name)
            elif self.settings.smart_formatting_enabled and app_info.category != "raw":
                self._ui_set_state("processing", f"Formatting · {app_info.category.title()}")
                fmt = self.formatter.format_dictation(raw_text, app_info.category, app_info.name)
            else:
                fmt = FormatResult(text=raw_text, latency_s=0.0, used_llm=False)

            final_text = fmt.text.strip()
            if not final_text:
                self.system_io.play_sound("error", self.settings.sounds_enabled)
                self._ui_set_state("idle", "")
                return

            if self.settings.output_mode == "typewriter":
                self._ui_set_state("processing", "Typing...")
                out_s = self.system_io.type_text(
                    final_text,
                    char_delay_seconds=self.settings.type_char_delay_seconds,
                    app_category=app_info.category,
                )
                done_lbl = "Typed"
            else:
                out_s = self.system_io.paste_text(final_text)
                done_lbl = "Pasted"

            total_s = time.perf_counter() - t0
            self._last_record = TranscriptRecord(
                mode=mode,
                app_name=app_info.name,
                app_category=app_info.category,
                raw_text=raw_text,
                final_text=final_text,
                selected_text=selected_text,
                audio_s=capture.duration,
                whisper_s=whisper_s,
                ollama_s=fmt.latency_s,
                paste_s=out_s,
                total_s=total_s,
                used_llm=fmt.used_llm,
            )
            self.system_io.play_sound("success", self.settings.sounds_enabled)
            self._ui_set_state("done", done_lbl)
        except Exception as exc:
            logger.exception("Pipeline error: %s", exc)
            self.system_io.play_sound("error", self.settings.sounds_enabled)
            self._ui_set_state("idle", "")
        finally:
            with self._processing_lock:
                self._is_processing = False

    def _shutdown(self) -> None:
        self._stop_event.set()
        self.recorder.abort()
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
        if self._tray is not None:
            try:
                self._tray.stop()
            except Exception:
                pass
        try:
            self.root.quit()
        except Exception:
            pass

    def run(self) -> int:
        self._start_tray()
        if self.hud.enabled:
            self.hud.show_state("loading", "Loading Whisper...")
        if self.settings.open_settings_on_launch and "--background" not in sys.argv:
            self.settings_window.show(self.settings)

        threading.Thread(target=self._startup_warmup, daemon=True).start()
        threading.Thread(target=self._controller_loop, daemon=True).start()
        self._start_hotkey_listener()

        self.root.after(40, self._drain_ui_queue)
        self.root.mainloop()
        return 0
