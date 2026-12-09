"""macOS system I/O: active window detection, safe clipboard handling, Cmd+C/V, and audio chimes."""

from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import AppKit
import Quartz

import config

logger = logging.getLogger("localflow.system_io")

# macOS virtual keycodes (ANSI US)
_VK_ANSI_C = 0x08
_VK_ANSI_V = 0x09
_VK_RETURN = 0x24
_VK_TAB = 0x30

_clipboard_lock = threading.Lock()
_typing_lock = threading.Lock()


@dataclass(frozen=True)
class ActiveAppInfo:
    """Metadata and formatting category for the currently focused macOS app."""

    name: str
    bundle_id: str
    category: str


def categorize_app(app_name: str, bundle_id: str) -> str:
    """Resolve an application's name and bundle ID to 'code', 'messages', 'email', or 'notes'."""
    name_lower = (app_name or "").strip().lower()
    bundle_lower = (bundle_id or "").strip().lower()

    for category, (bundle_prefixes, name_matches) in config.APP_CATEGORY_RULES.items():
        if any(bundle_lower.startswith(prefix) for prefix in bundle_prefixes):
            return category
        if name_lower in name_matches:
            return category

    return "notes"


def get_active_app() -> ActiveAppInfo:
    """Inspect the frontmost macOS application via NSWorkspace."""
    try:
        app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
        if app is None:
            return ActiveAppInfo(name="Unknown", bundle_id="", category="notes")
        name = str(app.localizedName() or "Unknown")
        bundle_id = str(app.bundleIdentifier() or "")
        category = categorize_app(name, bundle_id)
        return ActiveAppInfo(name=name, bundle_id=bundle_id, category=category)
    except Exception as exc:
        logger.warning("Failed to detect active window: %s", exc)
        return ActiveAppInfo(name="Unknown", bundle_id="", category="notes")


def _snapshot_pasteboard(pb: AppKit.NSPasteboard) -> List[Dict[str, object]]:
    """Capture all items and UTI payloads currently stored on NSPasteboard."""
    snapshot: List[Dict[str, object]] = []
    items = pb.pasteboardItems() or []
    for item in items:
        item_data: Dict[str, object] = {}
        for uti in item.types() or []:
            data = item.dataForType_(uti)
            if data is not None:
                item_data[str(uti)] = AppKit.NSData.dataWithData_(data)
        if item_data:
            snapshot.append(item_data)
    return snapshot


def _restore_pasteboard(pb: AppKit.NSPasteboard, snapshot: List[Dict[str, object]]) -> None:
    """Restore a previously captured NSPasteboard snapshot."""
    pb.clearContents()
    if not snapshot:
        return

    restored_items: List[AppKit.NSPasteboardItem] = []
    for item_data in snapshot:
        pb_item = AppKit.NSPasteboardItem.alloc().init()
        wrote_any = False
        for uti, data in item_data.items():
            if pb_item.setData_forType_(data, uti):
                wrote_any = True
        if wrote_any:
            restored_items.append(pb_item)

    if restored_items:
        pb.writeObjects_(restored_items)


def _send_command_shortcut(virtual_keycode: int) -> None:
    """Synthesize Cmd+<key> via an isolated Quartz CGEventSource."""
    source = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStatePrivate)

    key_down = Quartz.CGEventCreateKeyboardEvent(source, virtual_keycode, True)
    Quartz.CGEventSetFlags(key_down, Quartz.kCGEventFlagMaskCommand)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, key_down)

    time.sleep(0.015)

    key_up = Quartz.CGEventCreateKeyboardEvent(source, virtual_keycode, False)
    Quartz.CGEventSetFlags(key_up, 0)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, key_up)


def copy_text_to_clipboard(text: str) -> None:
    """Write plain text directly to the macOS clipboard."""
    with _clipboard_lock:
        pb = AppKit.NSPasteboard.generalPasteboard()
        pb.clearContents()
        pb.setString_forType_(text, AppKit.NSPasteboardTypeString)


def capture_selected_text(wait_seconds: float = config.COPY_WAIT_SECONDS) -> Optional[str]:
    """
    Capture currently highlighted text in the frontmost app via Cmd+C
    without permanently clobbering the user's existing clipboard.
    """
    with _clipboard_lock:
        pb = AppKit.NSPasteboard.generalPasteboard()
        backup = _snapshot_pasteboard(pb)
        pb.clearContents()
        initial_change_count = pb.changeCount()

        try:
            _send_command_shortcut(_VK_ANSI_C)
            deadline = time.monotonic() + max(wait_seconds, 0.05)
            while time.monotonic() < deadline:
                if pb.changeCount() != initial_change_count:
                    break
                time.sleep(0.015)

            if pb.changeCount() == initial_change_count:
                logger.info("No selection captured (clipboard changeCount did not advance).")
                return None

            captured = pb.stringForType_(AppKit.NSPasteboardTypeString)
            if captured is None:
                return None
            return str(captured)
        finally:
            try:
                _restore_pasteboard(pb, backup)
            except Exception as exc:
                logger.warning("Failed to restore clipboard after Cmd+C capture: %s", exc)


def paste_text(
    text: str,
    restore_delay_seconds: float = config.PASTE_RESTORE_DELAY_SECONDS,
) -> float:
    """
    Back up clipboard, write text, simulate Cmd+V, wait 0.15s, and restore original clipboard.
    Returns elapsed seconds for the paste + restore cycle.
    """
    t0 = time.perf_counter()
    with _clipboard_lock:
        pb = AppKit.NSPasteboard.generalPasteboard()
        backup = _snapshot_pasteboard(pb)
        try:
            pb.clearContents()
            ok = pb.setString_forType_(text, AppKit.NSPasteboardTypeString)
            if not ok:
                raise RuntimeError("NSPasteboard.setString_forType_ returned False")

            _send_command_shortcut(_VK_ANSI_V)
            time.sleep(restore_delay_seconds)
        finally:
            try:
                _restore_pasteboard(pb, backup)
            except Exception as exc:
                logger.warning("Failed to restore original clipboard after paste: %s", exc)

    elapsed = time.perf_counter() - t0
    logger.debug("Pasted %d chars and restored clipboard in %.2fs.", len(text), elapsed)
    return elapsed


def _post_special_key(source: object, virtual_keycode: int, flags: int = 0) -> None:
    """Post a press+release CGEvent for a special virtual keycode (Return, Tab)."""
    key_down = Quartz.CGEventCreateKeyboardEvent(source, virtual_keycode, True)
    Quartz.CGEventSetFlags(key_down, flags)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, key_down)

    key_up = Quartz.CGEventCreateKeyboardEvent(source, virtual_keycode, False)
    Quartz.CGEventSetFlags(key_up, 0)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, key_up)


def _post_unicode_char(source: object, ch: str) -> None:
    """Post a press+release CGEvent carrying a single Unicode character."""
    u16_len = len(ch.encode("utf-16-le")) // 2
    key_down = Quartz.CGEventCreateKeyboardEvent(source, 0, True)
    Quartz.CGEventSetFlags(key_down, 0)
    Quartz.CGEventKeyboardSetUnicodeString(key_down, u16_len, ch)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, key_down)

    key_up = Quartz.CGEventCreateKeyboardEvent(source, 0, False)
    Quartz.CGEventSetFlags(key_up, 0)
    Quartz.CGEventKeyboardSetUnicodeString(key_up, u16_len, ch)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, key_up)


def type_text(
    text: str,
    char_delay_seconds: float = config.TYPE_CHAR_DELAY_SECONDS,
    app_category: str = "default",
) -> float:
    """
    Type text character-by-character into the focused macOS app via Quartz CGEvents.
    Uses Shift+Return for newlines in messaging apps so chat messages don't send prematurely.
    Returns total elapsed seconds.
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    delay = max(0.0, float(char_delay_seconds))
    newline_flags = Quartz.kCGEventFlagMaskShift if app_category in ("messages", "messaging") else 0

    t0 = time.perf_counter()
    with _typing_lock:
        source = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStatePrivate)
        total_chars = len(normalized)
        for idx, ch in enumerate(normalized):
            if ch == "\n":
                _post_special_key(source, _VK_RETURN, flags=newline_flags)
            elif ch == "\t":
                _post_special_key(source, _VK_TAB, flags=0)
            else:
                _post_unicode_char(source, ch)

            if delay > 0.0 and idx < total_chars - 1:
                time.sleep(delay)

    elapsed = time.perf_counter() - t0
    logger.debug("Typed %d chars (delay=%.3fs) in %.2fs.", len(normalized), delay, elapsed)
    return elapsed


def play_sound(sound_path: str, enabled: bool = True) -> None:
    """Play a macOS system chime asynchronously via afplay."""
    if not enabled or not sound_path:
        return
    if not os.path.exists(sound_path):
        logger.debug("Sound file not found: %s", sound_path)
        return
    try:
        subprocess.Popen(
            ["afplay", sound_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception as exc:
        logger.debug("Failed to play sound %s: %s", sound_path, exc)
