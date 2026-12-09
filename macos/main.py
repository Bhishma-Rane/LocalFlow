"""LocalFlow entry point: rumps menu bar UI + pynput global hotkey orchestration."""

from __future__ import annotations

import logging
import queue
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

_MACOS_DIR = str(Path(__file__).resolve().parent)
_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
for _p in (_REPO_ROOT, _MACOS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import AppKit
import rumps
from PyObjCTools import AppHelper
from pynput import keyboard

import config
import system_io
from shared.audio import AudioCaptureResult, AudioRecorder, preprocess_audio
from shared.formatter import FormatResult, TextFormatter
from hud import FloatingHUD, TranscriptWindow
from settings_ui import SettingsWindow
from transcriber import WhisperTranscriber

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("localflow.main")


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
    """Compare pynput Key and KeyCode objects reliably across macOS event representations."""
    if received == target:
        return True
    received_vk = getattr(received, "vk", None)
    if received_vk is None and hasattr(received, "value"):
        received_vk = getattr(received.value, "vk", None)
    target_vk = getattr(target, "vk", None)
    if target_vk is None and hasattr(target, "value"):
        target_vk = getattr(target.value, "vk", None)
    return received_vk is not None and target_vk is not None and received_vk == target_vk


class LocalFlowApp(rumps.App):
    """macOS menu bar application for 100% local voice dictation and text editing."""

    TITLE_LOADING = "◌"
    TITLE_IDLE = "◎"
    TITLE_RECORDING = "●"
    TITLE_PROCESSING = "◐"

    SYMBOL_MAP = {
        "loading": "arrow.down.circle",
        "idle": "waveform",
        "recording": "mic.fill",
        "processing": "sparkles",
        "done": "waveform",
    }

    def __init__(self) -> None:
        super().__init__("LocalFlow", title=self.TITLE_LOADING, quit_button=None)

        self.settings = config.load_settings()
        self._dictation_hotkey = config.resolve_hotkey(self.settings.dictation_hotkey)
        self._edit_hotkey = config.resolve_hotkey(self.settings.edit_hotkey)

        whisper_lang = (
            None
            if self.settings.whisper_language.lower() in ("", "auto")
            else self.settings.whisper_language
        )
        self.recorder = AudioRecorder(min_duration=self.settings.min_recording_seconds)
        self.transcriber = WhisperTranscriber(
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
        self.hud = FloatingHUD(levels_provider=self.recorder.get_live_levels)
        self.hud.enabled = self.settings.hud_enabled
        self.transcript_window = TranscriptWindow(on_copy_text=self._copy_from_window)
        self.settings_window = SettingsWindow(on_apply=self._apply_settings)

        self.smart_formatting_enabled: bool = self.settings.smart_formatting_enabled
        self.sounds_enabled: bool = self.settings.sounds_enabled
        self.context_override: str = self.settings.context_override

        self._last_record: Optional[TranscriptRecord] = None
        self._event_queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self._stop_event = threading.Event()
        self._listener: Optional[keyboard.Listener] = None

        # State owned exclusively by _controller_loop
        self._active_mode: Optional[str] = None
        self._active_app = system_io.ActiveAppInfo("Unknown", "", "default")
        self._pending_selection: Optional[str] = None
        self._pressed_modes: set[str] = set()
        self._processing_lock = threading.Lock()
        self._is_processing = False

        # Build Menu Bar Items
        self.status_item = rumps.MenuItem("Status: Loading Whisper model...")
        self.status_item.set_callback(None)

        self.hotkey_info_item = rumps.MenuItem(self._format_hotkey_info())
        self.hotkey_info_item.set_callback(None)

        self.noise_item = rumps.MenuItem(
            "Background Noise Removal",
            callback=self.on_toggle_noise_reduction,
        )
        self.noise_item.state = 1 if self.settings.noise_reduction_enabled else 0

        self.smart_format_item = rumps.MenuItem(
            "Smart Text Cleanup",
            callback=self.on_toggle_smart_formatting,
        )
        self.smart_format_item.state = 1 if self.smart_formatting_enabled else 0

        self.sounds_item = rumps.MenuItem(
            "Sound Effects",
            callback=self.on_toggle_sounds,
        )
        self.sounds_item.state = 1 if self.sounds_enabled else 0

        self.hud_item = rumps.MenuItem(
            "Floating Top Bar",
            callback=self.on_toggle_hud,
        )
        self.hud_item.state = 1 if self.hud.enabled else 0

        self.context_menu = rumps.MenuItem("Writing Mode")
        self._context_items = {
            mode_key: rumps.MenuItem(mode_label, callback=self._make_context_cb(mode_key))
            for mode_key, mode_label, _desc in config.DICTATION_MODES
        }
        for key, item in self._context_items.items():
            item.state = 1 if key == self.context_override else 0
            self.context_menu.add(item)

        self.last_transcript_item = rumps.MenuItem(
            "View Last Transcript",
            callback=self.on_view_last_transcript,
        )
        self.copy_last_item = rumps.MenuItem(
            "Copy Last Transcript",
            callback=self.on_copy_last_transcript,
        )
        self.settings_item = rumps.MenuItem(
            "Settings...",
            callback=self.on_open_settings,
            key=",",
        )
        self.quit_item = rumps.MenuItem("Quit LocalFlow", callback=self.on_quit)

        self.menu = [
            self.status_item,
            self.hotkey_info_item,
            None,
            self.settings_item,
            self.last_transcript_item,
            self.copy_last_item,
            None,
            self.context_menu,
            self.noise_item,
            self.smart_format_item,
            self.sounds_item,
            self.hud_item,
            None,
            self.quit_item,
        ]

        # Present initial loading HUD and Settings window (unless disabled or --background)
        if self.hud.enabled:
            AppHelper.callAfter(self.hud.show_state, "loading", "Loading Whisper...")
        if self.settings.open_settings_on_launch and "--background" not in sys.argv:
            AppHelper.callAfter(self.settings_window.show, self.settings)
        self._start_background_services()

    def _format_hotkey_info(self) -> str:
        mode_tag = "Typewriter" if self.settings.output_mode == "typewriter" else "Paste"
        return (
            f"Dictate: {self.settings.dictation_hotkey} | "
            f"Edit: {self.settings.edit_hotkey} | {mode_tag}"
        )

    # ------------------------------------------------------------------
    # Thread-safe UI & Settings helpers
    # ------------------------------------------------------------------
    def _apply_menubar_symbol(self, hud_state: str, fallback_title: str) -> None:
        symbol_name = self.SYMBOL_MAP.get(hud_state, "waveform")
        nsapp = getattr(self, "_nsapp", None)
        status_item = getattr(nsapp, "nsstatusitem", None) if nsapp is not None else None
        if status_item is not None and hasattr(status_item, "button"):
            btn = status_item.button()
            img = AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_(
                symbol_name, "LocalFlow"
            )
            if btn is not None and img is not None:
                if hasattr(AppKit, "NSImageSymbolConfiguration"):
                    cfg = AppKit.NSImageSymbolConfiguration.configurationWithPointSize_weight_(
                        13.5, AppKit.NSFontWeightMedium
                    )
                    img = img.imageWithSymbolConfiguration_(cfg)
                img.setTemplate_(True)
                btn.setImage_(img)
                self.title = " LocalFlow"
                return
        self.title = f"{fallback_title} LocalFlow"

    def _ui_set_state(
        self,
        title: str,
        status_text: Optional[str] = None,
        *,
        hud_state: Optional[str] = None,
        hud_label: Optional[str] = None,
    ) -> None:
        def _apply() -> None:
            effective_state = hud_state or "idle"
            self._apply_menubar_symbol(effective_state, title)
            if status_text is not None:
                self.status_item.title = status_text
            if hud_state == "idle":
                self.hud.minimize()
            elif hud_state == "done":
                self.hud.flash_done(hud_label or "Done")
            elif hud_state is not None:
                self.hud.show_state(hud_state, hud_label or "LocalFlow")

        AppHelper.callAfter(_apply)

    def _copy_from_window(self, text: str) -> None:
        system_io.copy_text_to_clipboard(text)
        logger.info("Copied last transcript output to clipboard.")

    def _persist_settings(self) -> None:
        try:
            config.save_settings(self.settings)
        except Exception as exc:
            logger.warning("Failed to persist settings to %s: %s", config.SETTINGS_FILE, exc)

    def _apply_settings(self, updated: config.AppSettings) -> None:
        prev_model = self.settings.whisper_model
        self.settings = updated.normalized()

        self._dictation_hotkey = config.resolve_hotkey(self.settings.dictation_hotkey)
        self._edit_hotkey = config.resolve_hotkey(self.settings.edit_hotkey)

        self.smart_formatting_enabled = self.settings.smart_formatting_enabled
        self.sounds_enabled = self.settings.sounds_enabled
        self.context_override = self.settings.context_override
        self.hud.enabled = self.settings.hud_enabled
        if not self.hud.enabled:
            self.hud.minimize()

        self.recorder.min_duration = self.settings.min_recording_seconds

        self.transcriber.model_repo = self.settings.whisper_model
        self.transcriber.initial_prompt = config.build_initial_prompt(self.settings.custom_vocabulary)
        self.transcriber.language = (
            None
            if self.settings.whisper_language.lower() in ("", "auto")
            else self.settings.whisper_language
        )

        self.formatter.ollama_url = self.settings.ollama_url
        self.formatter.model = self.settings.ollama_model
        self.formatter.temperature = self.settings.ollama_temperature
        self.formatter.keep_alive = self.settings.ollama_keep_alive

        # Sync menu bar items
        self.hotkey_info_item.title = self._format_hotkey_info()
        self.noise_item.state = 1 if self.settings.noise_reduction_enabled else 0
        self.smart_format_item.state = 1 if self.smart_formatting_enabled else 0
        self.sounds_item.state = 1 if self.sounds_enabled else 0
        self.hud_item.state = 1 if self.hud.enabled else 0
        for key, item in self._context_items.items():
            item.state = 1 if key == self.context_override else 0

        self._persist_settings()
        logger.info(
            "Settings applied (output=%s, delay=%.3fs, noise_reduction=%s, mode=%s, dictate=%s, edit=%s).",
            self.settings.output_mode,
            self.settings.type_char_delay_seconds,
            self.settings.noise_reduction_enabled,
            self.settings.context_override,
            self.settings.dictation_hotkey,
            self.settings.edit_hotkey,
        )

        if self.settings.whisper_model != prev_model:
            self._ui_set_state(
                self.TITLE_LOADING,
                f"Status: Loading {self.settings.whisper_model}...",
                hud_state="loading",
                hud_label="Loading Whisper...",
            )

            def _reload_whisper() -> None:
                try:
                    elapsed = self.transcriber.preload()
                    self._ui_set_state(
                        self.TITLE_IDLE,
                        f"Status: Ready (Whisper reloaded in {elapsed:.1f}s)",
                        hud_state="idle",
                    )
                except Exception as exc:
                    logger.exception("Failed to load new Whisper model: %s", exc)
                    self._ui_set_state(self.TITLE_IDLE, f"Status: Model error ({exc})", hud_state="idle")

            threading.Thread(target=_reload_whisper, name="ModelReloadThread", daemon=True).start()

    # ------------------------------------------------------------------
    # Menu Callbacks
    # ------------------------------------------------------------------
    def on_toggle_noise_reduction(self, sender: rumps.MenuItem) -> None:
        self.settings.noise_reduction_enabled = not self.settings.noise_reduction_enabled
        sender.state = 1 if self.settings.noise_reduction_enabled else 0
        self._persist_settings()
        logger.info(
            "Background noise removal %s.",
            "enabled" if self.settings.noise_reduction_enabled else "disabled",
        )

    def on_toggle_smart_formatting(self, sender: rumps.MenuItem) -> None:
        self.smart_formatting_enabled = not self.smart_formatting_enabled
        self.settings.smart_formatting_enabled = self.smart_formatting_enabled
        sender.state = 1 if self.smart_formatting_enabled else 0
        self._persist_settings()
        logger.info("Smart Text Cleanup %s.", "enabled" if self.smart_formatting_enabled else "disabled")

    def on_toggle_sounds(self, sender: rumps.MenuItem) -> None:
        self.sounds_enabled = not self.sounds_enabled
        self.settings.sounds_enabled = self.sounds_enabled
        sender.state = 1 if self.sounds_enabled else 0
        self._persist_settings()
        logger.info("Sound effects %s.", "enabled" if self.sounds_enabled else "disabled")

    def on_toggle_hud(self, sender: rumps.MenuItem) -> None:
        self.hud.enabled = not self.hud.enabled
        self.settings.hud_enabled = self.hud.enabled
        sender.state = 1 if self.hud.enabled else 0
        if not self.hud.enabled:
            AppHelper.callAfter(self.hud.minimize)
        self._persist_settings()
        logger.info("Floating Top Bar %s.", "enabled" if self.hud.enabled else "disabled")

    def _make_context_cb(self, mode_key: str):
        def _callback(_sender: rumps.MenuItem) -> None:
            self.context_override = mode_key
            self.settings.context_override = mode_key
            for key, item in self._context_items.items():
                item.state = 1 if key == mode_key else 0
            self._persist_settings()
            logger.info("Writing mode set to: %s", mode_key)

        return _callback

    def on_open_settings(self, _sender: rumps.MenuItem) -> None:
        self.settings_window.show(self.settings)

    def on_copy_last_transcript(self, _sender: rumps.MenuItem) -> None:
        rec = self._last_record
        if rec is None:
            rumps.alert(
                title="LocalFlow",
                message="No dictation or edit has been completed in this session yet.",
            )
            return
        system_io.copy_text_to_clipboard(rec.final_text)
        logger.info("Copied last transcript output to clipboard.")

    def on_view_last_transcript(self, _sender: rumps.MenuItem) -> None:
        rec = self._last_record
        if rec is None:
            rumps.alert(
                title="LocalFlow",
                message="No dictation or edit has been completed in this session yet.",
            )
            return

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

    def on_quit(self, _sender: rumps.MenuItem) -> None:
        logger.info("Shutting down LocalFlow...")
        self._stop_event.set()
        self.recorder.abort()
        self.hud.minimize()
        self.settings_window.close()
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
        rumps.quit_application()

    # ------------------------------------------------------------------
    # Startup & Global Hotkeys
    # ------------------------------------------------------------------
    def _start_background_services(self) -> None:
        threading.Thread(target=self._startup_warmup, name="WarmupThread", daemon=True).start()
        threading.Thread(target=self._controller_loop, name="ControllerThread", daemon=True).start()
        self._start_hotkey_listener()

    def _startup_warmup(self) -> None:
        try:
            whisper_s = self.transcriber.preload()
            self._ui_set_state(
                self.TITLE_LOADING,
                "Status: Connecting to Ollama...",
                hud_state="loading",
                hud_label="Warming Ollama...",
            )
            ollama_ok = self.formatter.warmup()
            ollama_status = "Ollama pinned" if ollama_ok else "Ollama offline (raw fallback)"
            self._ui_set_state(
                self.TITLE_IDLE,
                f"Status: Ready (Whisper {whisper_s:.1f}s | {ollama_status})",
                hud_state="idle",
            )
        except Exception as exc:
            logger.exception("Model startup preload failed: %s", exc)
            self._ui_set_state(
                self.TITLE_IDLE,
                f"Status: Startup warning ({exc})",
                hud_state="idle",
            )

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

        def _run_listener() -> None:
            try:
                with keyboard.Listener(on_press=_on_press, on_release=_on_release) as listener:
                    self._listener = listener
                    listener.join()
            except Exception as exc:
                logger.exception(
                    "Global hotkey listener failed (check Accessibility/Input Monitoring permissions): %s",
                    exc,
                )
                self._ui_set_state(
                    self.TITLE_IDLE,
                    "Status: Hotkey listener error (check macOS permissions)",
                    hud_state="idle",
                )

        threading.Thread(target=_run_listener, name="HotkeyListener", daemon=True).start()

    # ------------------------------------------------------------------
    # Sequential Hotkey State Machine
    # ------------------------------------------------------------------
    def _controller_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                action, mode = self._event_queue.get(timeout=0.2)
            except queue.Empty:
                continue

            if action == "press":
                if mode in self._pressed_modes:
                    continue  # Ignore OS key-repeat events while held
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
                logger.info("Ignoring %s hotkey while previous job is still processing.", mode)
                return

        app_info = system_io.get_active_app()
        if self.context_override != "auto":
            app_info = system_io.ActiveAppInfo(
                name=app_info.name,
                bundle_id=app_info.bundle_id,
                category=self.context_override,
            )

        selected_text: Optional[str] = None
        if mode == "edit":
            selected_text = system_io.capture_selected_text()
            if not selected_text or not selected_text.strip():
                logger.info("Highlight-to-Edit aborted: no text selected in %s.", app_info.name)
                system_io.play_sound(config.SOUND_ERROR, self.sounds_enabled)
                self._ui_set_state(
                    self.TITLE_IDLE,
                    "Status: No text highlighted for Edit mode",
                    hud_state="idle",
                )
                return

        try:
            self.recorder.start()
        except Exception as exc:
            logger.exception("Failed to start microphone recording (check Microphone permission): %s", exc)
            system_io.play_sound(config.SOUND_ERROR, self.sounds_enabled)
            self._ui_set_state(
                self.TITLE_IDLE,
                f"Status: Mic error ({exc})",
                hud_state="idle",
            )
            return

        self._active_mode = mode
        self._active_app = app_info
        self._pending_selection = selected_text
        system_io.play_sound(config.SOUND_RECORD_START, self.sounds_enabled)
        mode_label = "Dictation" if mode == "dictation" else "Highlight-to-Edit"
        target_badge = app_info.name if self.context_override == "auto" else app_info.category.title()
        hud_label = f"Listening · {target_badge}" if mode == "dictation" else f"Editing · {app_info.name}"
        self._ui_set_state(
            self.TITLE_RECORDING,
            f"Status: Recording {mode_label} ({app_info.name})...",
            hud_state="recording",
            hud_label=hud_label,
        )
        logger.info("Recording started [%s] in %s (%s).", mode, app_info.name, app_info.category)

    def _handle_release(self, mode: str) -> None:
        if self._active_mode != mode:
            return

        active_app = self._active_app
        selected_text = self._pending_selection
        self._active_mode = None
        self._pending_selection = None

        capture = self.recorder.stop()
        if capture.audio is None:
            self._ui_set_state(
                self.TITLE_IDLE,
                f"Status: Ready (skipped: {capture.skip_reason})",
                hud_state="idle",
            )
            return

        system_io.play_sound(config.SOUND_RECORD_STOP, self.sounds_enabled)
        with self._processing_lock:
            self._is_processing = True

        self._ui_set_state(
            self.TITLE_PROCESSING,
            f"Status: Cleaning & transcribing ({capture.duration:.1f}s)...",
            hud_state="processing",
            hud_label="Cleaning audio..." if self.settings.noise_reduction_enabled else "Transcribing...",
        )
        threading.Thread(
            target=self._process_pipeline,
            args=(mode, capture, active_app, selected_text),
            name="PipelineWorker",
            daemon=True,
        ).start()

    # ------------------------------------------------------------------
    # Background Audio Cleanup -> Transcription -> Formatting -> Output Pipeline
    # ------------------------------------------------------------------
    def _process_pipeline(
        self,
        mode: str,
        capture: AudioCaptureResult,
        app_info: system_io.ActiveAppInfo,
        selected_text: Optional[str],
    ) -> None:
        pipeline_t0 = time.perf_counter()
        try:
            assert capture.audio is not None
            cleaned_audio, prep_s = preprocess_audio(
                capture.audio,
                denoise=self.settings.noise_reduction_enabled,
            )
            self._ui_set_state(
                self.TITLE_PROCESSING,
                f"Status: Transcribing ({capture.duration:.1f}s)...",
                hud_state="processing",
                hud_label="Transcribing...",
            )
            raw_text, whisper_s = self.transcriber.transcribe(cleaned_audio)
            logger.info("Audio cleanup finished in %.1f ms (denoise=%s).", prep_s * 1000.0, self.settings.noise_reduction_enabled)
            if not raw_text:
                logger.info("Whisper returned empty transcript; skipping output.")
                system_io.play_sound(config.SOUND_ERROR, self.sounds_enabled)
                self._ui_set_state(
                    self.TITLE_IDLE,
                    "Status: Ready (no speech detected)",
                    hud_state="idle",
                )
                return

            if mode == "edit" and selected_text is not None:
                self._ui_set_state(
                    self.TITLE_PROCESSING,
                    "Status: Rewriting selection...",
                    hud_state="processing",
                    hud_label="Rewriting...",
                )
                fmt = self.formatter.format_edit(
                    selected_text=selected_text,
                    instruction=raw_text,
                    app_category=app_info.category,
                    app_name=app_info.name,
                )
            elif self.smart_formatting_enabled and app_info.category != "raw":
                self._ui_set_state(
                    self.TITLE_PROCESSING,
                    f"Status: Formatting ({app_info.category})...",
                    hud_state="processing",
                    hud_label=f"Formatting · {app_info.category.title()}",
                )
                fmt = self.formatter.format_dictation(
                    raw_text=raw_text,
                    app_category=app_info.category,
                    app_name=app_info.name,
                )
            else:
                fmt = FormatResult(text=raw_text, latency_s=0.0, used_llm=False)

            final_text = fmt.text.strip()
            if not final_text:
                system_io.play_sound(config.SOUND_ERROR, self.sounds_enabled)
                self._ui_set_state(
                    self.TITLE_IDLE,
                    "Status: Ready (empty output)",
                    hud_state="idle",
                )
                return

            if self.settings.output_mode == "typewriter":
                self._ui_set_state(
                    self.TITLE_PROCESSING,
                    "Status: Typing text...",
                    hud_state="processing",
                    hud_label="Typing...",
                )
                output_s = system_io.type_text(
                    final_text,
                    char_delay_seconds=self.settings.type_char_delay_seconds,
                    app_category=app_info.category,
                )
                done_label = "Typed"
            else:
                output_s = system_io.paste_text(final_text)
                done_label = "Pasted"

            total_s = time.perf_counter() - pipeline_t0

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
                paste_s=output_s,
                total_s=total_s,
                used_llm=fmt.used_llm,
            )

            system_io.play_sound(config.SOUND_SUCCESS, self.sounds_enabled)
            logger.info(
                "Pipeline complete [%s | %s (%s)] audio=%.2fs | whisper=%.2fs | ollama=%.2fs (used=%s) | %s=%.2fs | total=%.2fs",
                mode,
                app_info.name,
                app_info.category,
                capture.duration,
                whisper_s,
                fmt.latency_s,
                fmt.used_llm,
                self.settings.output_mode,
                output_s,
                total_s,
            )
            self._ui_set_state(
                self.TITLE_IDLE,
                f"Status: Ready (last: {total_s:.2f}s | {app_info.category})",
                hud_state="done",
                hud_label=done_label,
            )
        except Exception as exc:
            logger.exception("Pipeline error: %s", exc)
            system_io.play_sound(config.SOUND_ERROR, self.sounds_enabled)
            self._ui_set_state(
                self.TITLE_IDLE,
                f"Status: Error ({exc})",
                hud_state="idle",
            )
        finally:
            with self._processing_lock:
                self._is_processing = False


def main() -> int:
    settings = config.load_settings()
    logger.info(
        "Starting LocalFlow (dictation=%s, edit=%s, output=%s, delay=%.3fs, whisper=%s, ollama=%s)...",
        settings.dictation_hotkey,
        settings.edit_hotkey,
        settings.output_mode,
        settings.type_char_delay_seconds,
        settings.whisper_model,
        settings.ollama_model,
    )
    app = LocalFlowApp()
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
