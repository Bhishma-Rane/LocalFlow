"""Linux system I/O (X11 & Wayland): active window detection, typing, safe clipboard, and chimes."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Optional

import pyperclip
from pynput import keyboard

from shared import core_config as config

logger = logging.getLogger("localflow.linux.system_io")

_clipboard_lock = threading.Lock()
_typing_lock = threading.Lock()
_kb_controller = keyboard.Controller()


@dataclass(frozen=True)
class ActiveAppInfo:
    """Metadata and formatting category for the currently focused Linux window."""

    name: str
    bundle_id: str
    category: str


def _is_wayland() -> bool:
    return bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"


def categorize_app(app_name: str, window_class: str) -> str:
    """Resolve a window title and WM_CLASS/app_id to 'code', 'messages', 'email', or 'notes'."""
    name_lower = (app_name or "").strip().lower()
    cls_lower = (window_class or "").strip().lower()

    for category, (prefixes, name_matches) in config.APP_CATEGORY_RULES.items():
        if any(p in cls_lower for p in prefixes):
            return category
        if any(m in name_lower or m in cls_lower for m in name_matches):
            return category

    return "notes"


def _run_stdout(cmd: list[str], timeout: float = 1.0) -> str:
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        return (res.stdout or "").strip()
    except Exception:
        return ""


def get_active_app() -> ActiveAppInfo:
    """Detect the currently focused Linux window across X11 and common Wayland compositors."""
    try:
        if not _is_wayland() and shutil.which("xdotool"):
            win_id = _run_stdout(["xdotool", "getactivewindow"])
            if win_id:
                title = _run_stdout(["xdotool", "getactivewindow", "getwindowname"]) or "Unknown"
                cls_raw = _run_stdout(["xdotool", "getactivewindow", "getwindowclassname"])
                if not cls_raw and shutil.which("xprop"):
                    xprop_out = _run_stdout(["xprop", "-id", win_id, "WM_CLASS"])
                    cls_raw = xprop_out.split("=")[-1].strip() if "=" in xprop_out else ""
                display = cls_raw or title
                return ActiveAppInfo(name=display, bundle_id=cls_raw, category=categorize_app(title, cls_raw))

        if shutil.which("hyprctl"):
            import json

            raw = _run_stdout(["hyprctl", "activewindow", "-j"])
            if raw:
                data = json.loads(raw)
                cls_name = str(data.get("class") or "")
                title = str(data.get("title") or cls_name or "Unknown")
                return ActiveAppInfo(name=cls_name or title, bundle_id=cls_name, category=categorize_app(title, cls_name))

        if shutil.which("swaymsg"):
            import json

            raw = _run_stdout(["swaymsg", "-t", "get_tree"])
            if raw:
                stack = [json.loads(raw)]
                while stack:
                    node = stack.pop()
                    if node.get("focused"):
                        app_id = str(node.get("app_id") or "")
                        title = str(node.get("name") or app_id or "Unknown")
                        return ActiveAppInfo(name=app_id or title, bundle_id=app_id, category=categorize_app(title, app_id))
                    stack.extend(node.get("nodes", []))
                    stack.extend(node.get("floating_nodes", []))
    except Exception as exc:
        logger.debug("Active window detection fallback: %s", exc)

    return ActiveAppInfo(name="Linux", bundle_id="", category="notes")


def copy_text_to_clipboard(text: str) -> None:
    with _clipboard_lock:
        if _is_wayland() and shutil.which("wl-copy"):
            subprocess.run(["wl-copy"], input=text, text=True, check=False)
        else:
            pyperclip.copy(text)


def _read_clipboard() -> str:
    if _is_wayland() and shutil.which("wl-paste"):
        return _run_stdout(["wl-paste", "--no-newline"])
    try:
        return pyperclip.paste()
    except Exception:
        return ""


def capture_selected_text(wait_seconds: float = config.COPY_WAIT_SECONDS) -> Optional[str]:
    """Capture highlighted text via Ctrl+C while restoring the original clipboard."""
    with _clipboard_lock:
        backup = _read_clipboard()
        try:
            if _is_wayland() and shutil.which("wl-copy"):
                subprocess.run(["wl-copy", "--clear"], check=False)
            else:
                pyperclip.copy("")

            with _kb_controller.pressed(keyboard.Key.ctrl):
                _kb_controller.tap("c")
            time.sleep(max(wait_seconds, 0.10))
            captured = _read_clipboard()
            return captured if captured else None
        finally:
            try:
                if _is_wayland() and shutil.which("wl-copy"):
                    subprocess.run(["wl-copy"], input=backup, text=True, check=False)
                else:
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
        backup = _read_clipboard()
        try:
            if _is_wayland() and shutil.which("wl-copy"):
                subprocess.run(["wl-copy"], input=text, text=True, check=False)
            else:
                pyperclip.copy(text)

            with _kb_controller.pressed(keyboard.Key.ctrl):
                _kb_controller.tap("v")
            time.sleep(restore_delay_seconds)
        finally:
            try:
                if _is_wayland() and shutil.which("wl-copy"):
                    subprocess.run(["wl-copy"], input=backup, text=True, check=False)
                else:
                    pyperclip.copy(backup)
            except Exception as exc:
                logger.warning("Failed to restore clipboard after Ctrl+V: %s", exc)
    return time.perf_counter() - t0


def type_text(
    text: str,
    char_delay_seconds: float = config.TYPE_CHAR_DELAY_SECONDS,
    app_category: str = "notes",
) -> float:
    """Type text character-by-character into the active Linux window."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    delay = max(0.0, float(char_delay_seconds))
    shift_newline = app_category in ("messages", "messaging")
    use_xdotool = not _is_wayland() and bool(shutil.which("xdotool"))
    use_wtype = _is_wayland() and bool(shutil.which("wtype"))

    t0 = time.perf_counter()
    with _typing_lock:
        total = len(normalized)
        for idx, ch in enumerate(normalized):
            if ch == "\n":
                if shift_newline:
                    if use_xdotool:
                        subprocess.run(["xdotool", "key", "shift+Return"], check=False)
                    elif use_wtype:
                        subprocess.run(["wtype", "-M", "shift", "-k", "Return", "-m", "shift"], check=False)
                    else:
                        with _kb_controller.pressed(keyboard.Key.shift):
                            _kb_controller.tap(keyboard.Key.enter)
                else:
                    if use_xdotool:
                        subprocess.run(["xdotool", "key", "Return"], check=False)
                    elif use_wtype:
                        subprocess.run(["wtype", "-k", "Return"], check=False)
                    else:
                        _kb_controller.tap(keyboard.Key.enter)
            elif ch == "\t":
                if use_xdotool:
                    subprocess.run(["xdotool", "key", "Tab"], check=False)
                elif use_wtype:
                    subprocess.run(["wtype", "-k", "Tab"], check=False)
                else:
                    _kb_controller.tap(keyboard.Key.tab)
            else:
                if use_xdotool:
                    subprocess.run(["xdotool", "type", "--clearmodifiers", "--delay", "0", "--", ch], check=False)
                elif use_wtype:
                    subprocess.run(["wtype", "--", ch], check=False)
                else:
                    _kb_controller.type(ch)

            if delay > 0.0 and idx < total - 1:
                time.sleep(delay)

    return time.perf_counter() - t0


def play_sound(kind: str, enabled: bool = True) -> None:
    """Play a subtle freedesktop chime asynchronously on Linux if available."""
    if not enabled:
        return
    sound_map = {
        "start": "/usr/share/sounds/freedesktop/stereo/message.oga",
        "stop": "/usr/share/sounds/freedesktop/stereo/bell.oga",
        "success": "/usr/share/sounds/freedesktop/stereo/complete.oga",
        "error": "/usr/share/sounds/freedesktop/stereo/dialog-warning.oga",
    }
    path = sound_map.get(kind, "")
    if not path or not os.path.exists(path):
        return

    player = shutil.which("paplay") or shutil.which("pw-play") or shutil.which("aplay")
    if not player:
        return
    try:
        subprocess.Popen([player, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass
