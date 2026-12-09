"""Windows system I/O: active window detection, Win32 Unicode typing, safe clipboard, and audio chimes."""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
import time
from dataclasses import dataclass
from typing import Optional

import pyperclip
from pynput import keyboard

from shared import core_config as config

logger = logging.getLogger("localflow.windows.system_io")

_clipboard_lock = threading.Lock()
_typing_lock = threading.Lock()
_kb_controller = keyboard.Controller()


@dataclass(frozen=True)
class ActiveAppInfo:
    """Metadata and formatting category for the currently focused Windows app."""

    name: str
    bundle_id: str
    category: str


def categorize_app(app_name: str, process_name: str) -> str:
    """Resolve a window title and process executable name to 'code', 'messages', 'email', or 'notes'."""
    name_lower = (app_name or "").strip().lower()
    proc_lower = (process_name or "").strip().lower()

    for category, (exe_prefixes, name_matches) in config.APP_CATEGORY_RULES.items():
        if any(proc_lower == prefix or proc_lower.startswith(prefix) for prefix in exe_prefixes):
            return category
        if any(m in name_lower for m in name_matches):
            return category

    return "notes"


def get_active_app() -> ActiveAppInfo:
    """Inspect the foreground Windows application via Win32 API."""
    if sys.platform != "win32":
        return ActiveAppInfo(name="Unknown", bundle_id="", category="notes")
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ActiveAppInfo(name="Unknown", bundle_id="", category="notes")

        length = user32.GetWindowTextLengthW(hwnd)
        title_buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title_buf, length + 1)
        title = title_buf.value or "Unknown"

        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_name = ""
        if pid.value:
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if hproc:
                try:
                    buf_len = ctypes.c_ulong(1024)
                    exe_buf = ctypes.create_unicode_buffer(1024)
                    if kernel32.QueryFullProcessImageNameW(hproc, 0, exe_buf, ctypes.byref(buf_len)):
                        proc_name = os.path.basename(exe_buf.value)
                finally:
                    kernel32.CloseHandle(hproc)

        display_name = proc_name.rsplit(".", 1)[0] if proc_name else title
        category = categorize_app(f"{title} {display_name}", proc_name)
        return ActiveAppInfo(name=display_name, bundle_id=proc_name, category=category)
    except Exception as exc:
        logger.warning("Failed to detect active Windows window: %s", exc)
        return ActiveAppInfo(name="Unknown", bundle_id="", category="notes")


def copy_text_to_clipboard(text: str) -> None:
    with _clipboard_lock:
        pyperclip.copy(text)


def capture_selected_text(wait_seconds: float = config.COPY_WAIT_SECONDS) -> Optional[str]:
    """Capture highlighted text via Ctrl+C while restoring the original clipboard."""
    with _clipboard_lock:
        try:
            backup = pyperclip.paste()
        except Exception:
            backup = ""
        try:
            pyperclip.copy("")
            with _kb_controller.pressed(keyboard.Key.ctrl):
                _kb_controller.tap("c")
            time.sleep(max(wait_seconds, 0.08))
            captured = pyperclip.paste()
            return captured if captured else None
        finally:
            try:
                pyperclip.copy(backup)
            except Exception as exc:
                logger.warning("Failed to restore clipboard after Ctrl+C: %s", exc)


def paste_text(
    text: str,
    restore_delay_seconds: float = config.PASTE_RESTORE_DELAY_SECONDS,
) -> float:
    """Back up clipboard, write text, simulate Ctrl+V, wait 0.15s, and restore clipboard."""
    t0 = time.perf_counter()
    with _clipboard_lock:
        try:
            backup = pyperclip.paste()
        except Exception:
            backup = ""
        try:
            pyperclip.copy(text)
            with _kb_controller.pressed(keyboard.Key.ctrl):
                _kb_controller.tap("v")
            time.sleep(restore_delay_seconds)
        finally:
            try:
                pyperclip.copy(backup)
            except Exception as exc:
                logger.warning("Failed to restore clipboard after Ctrl+V: %s", exc)
    return time.perf_counter() - t0


# Win32 SendInput structs for fast, layout-independent Unicode typing
_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004
_VK_RETURN = 0x0D
_VK_TAB = 0x09
_VK_SHIFT = 0x10


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("padding", ctypes.c_ubyte * 24)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("union", _INPUT_UNION)]


def _send_inputs(inputs: list[_INPUT]) -> None:
    arr = (_INPUT * len(inputs))(*inputs)
    ctypes.windll.user32.SendInput(len(inputs), arr, ctypes.sizeof(_INPUT))


def _vk_event(vk: int, key_up: bool = False) -> _INPUT:
    flags = _KEYEVENTF_KEYUP if key_up else 0
    return _INPUT(type=_INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(vk, 0, flags, 0, 0)))


def _unicode_event(code_unit: int, key_up: bool = False) -> _INPUT:
    flags = _KEYEVENTF_UNICODE | (_KEYEVENTF_KEYUP if key_up else 0)
    return _INPUT(type=_INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(0, code_unit, flags, 0, 0)))


def type_text(
    text: str,
    char_delay_seconds: float = config.TYPE_CHAR_DELAY_SECONDS,
    app_category: str = "notes",
) -> float:
    """Type text character-by-character into the focused Windows app using Win32 SendInput."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    delay = max(0.0, float(char_delay_seconds))
    shift_newline = app_category in ("messages", "messaging")

    t0 = time.perf_counter()
    with _typing_lock:
        total = len(normalized)
        for idx, ch in enumerate(normalized):
            if ch == "\n":
                if shift_newline:
                    _send_inputs([
                        _vk_event(_VK_SHIFT, False),
                        _vk_event(_VK_RETURN, False),
                        _vk_event(_VK_RETURN, True),
                        _vk_event(_VK_SHIFT, True),
                    ])
                else:
                    _send_inputs([_vk_event(_VK_RETURN, False), _vk_event(_VK_RETURN, True)])
            elif ch == "\t":
                _send_inputs([_vk_event(_VK_TAB, False), _vk_event(_VK_TAB, True)])
            else:
                u16_bytes = ch.encode("utf-16-le")
                events = []
                for pos in range(0, len(u16_bytes), 2):
                    code_unit = int.from_bytes(u16_bytes[pos : pos + 2], "little")
                    events.append(_unicode_event(code_unit, False))
                    events.append(_unicode_event(code_unit, True))
                _send_inputs(events)

            if delay > 0.0 and idx < total - 1:
                time.sleep(delay)

    return time.perf_counter() - t0


def play_sound(kind: str, enabled: bool = True) -> None:
    """Play a subtle non-blocking chime on Windows via winsound."""
    if not enabled or sys.platform != "win32":
        return

    def _beep() -> None:
        try:
            import winsound

            tones = {
                "start": (880, 45),
                "stop": (660, 45),
                "success": (1046, 60),
                "error": (330, 90),
            }
            freq, dur = tones.get(kind, (880, 45))
            winsound.Beep(freq, dur)
        except Exception:
            pass

    threading.Thread(target=_beep, daemon=True).start()
