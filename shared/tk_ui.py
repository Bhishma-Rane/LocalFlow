"""Cross-platform Apple-minimalist dark HUD, Settings GUI, and Transcript viewer using tkinter (Windows & Linux)."""

from __future__ import annotations

import math
import sys
import time
import tkinter as tk
from tkinter import ttk
from typing import Callable, List, Optional, Tuple

from shared import core_config as config

FONT_FAMILY = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"

BG_WINDOW = "#15171C"
BG_SIDEBAR = "#1A1D24"
BG_CARD = "#20242D"
BORDER_CARD = "#323744"
ACCENT_BLUE = "#0A84FF"
ACCENT_GREEN = "#30D158"
ACCENT_RED = "#FF453A"
TEXT_PRIMARY = "#F3F4F6"
TEXT_SECONDARY = "#9CA3AF"

HOTKEY_OPTIONS: List[Tuple[str, str]] = [
    ("ctrl_r", "Right Control"),
    ("alt_r", "Right Alt"),
    ("cmd_r", "Right Super / Win"),
    ("ctrl_l", "Left Control"),
    ("alt_l", "Left Alt"),
    ("f13", "F13"),
    ("f14", "F14"),
    ("f15", "F15"),
    ("f16", "F16"),
    ("f17", "F17"),
    ("f18", "F18"),
    ("f19", "F19"),
    ("f20", "F20"),
]

LANGUAGE_OPTIONS: List[Tuple[str, str]] = [
    ("en", "English"),
    ("auto", "Auto-Detect"),
    ("es", "Spanish"),
    ("fr", "French"),
    ("de", "German"),
    ("it", "Italian"),
    ("pt", "Portuguese"),
    ("ja", "Japanese"),
    ("ko", "Korean"),
    ("zh", "Chinese"),
]


def _rounded_rect_points(x1: float, y1: float, x2: float, y2: float, r: float) -> List[float]:
    return [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]


class FloatingHUD:
    """Floating top-center pill HUD with live wave bars and loading/processing animations."""

    def __init__(
        self,
        root: tk.Tk,
        levels_provider: Callable[[], List[float]],
        width: int = config.HUD_WIDTH,
        height: int = config.HUD_HEIGHT,
        bar_count: int = config.HUD_BAR_COUNT,
    ) -> None:
        self._root = root
        self._levels_provider = levels_provider
        self._w = int(width)
        self._h = int(height)
        self._bar_count = int(bar_count)

        self.enabled: bool = config.HUD_ENABLED_DEFAULT
        self._state: str = "idle"
        self._label: str = "LocalFlow"
        self._visible: bool = False
        self._bars: List[float] = [0.04] * self._bar_count
        self._phase: float = 0.0
        self._last_tick: float = time.monotonic()
        self._after_id: Optional[str] = None
        self._done_after_id: Optional[str] = None

        self._win = tk.Toplevel(self._root)
        self._win.withdraw()
        self._win.overrideredirect(True)
        try:
            self._win.attributes("-topmost", True)
        except Exception:
            pass
        if sys.platform == "win32":
            try:
                self._win.configure(bg="#010101")
                self._win.attributes("-transparentcolor", "#010101")
                canvas_bg = "#010101"
            except Exception:
                canvas_bg = BG_WINDOW
        else:
            canvas_bg = BG_WINDOW

        self._canvas = tk.Canvas(
            self._win,
            width=self._w,
            height=self._h,
            bg=canvas_bg,
            highlightthickness=0,
            bd=0,
        )
        self._canvas.pack(fill="both", expand=True)

    def _position_window(self, y_offset: int = 12) -> None:
        sw = self._root.winfo_screenwidth()
        x = max(0, (sw - self._w) // 2)
        self._win.geometry(f"{self._w}x{self._h}+{x}+{y_offset}")

    def show_state(self, state: str, label: str) -> None:
        if not self.enabled:
            self.minimize()
            return
        if self._done_after_id is not None:
            self._root.after_cancel(self._done_after_id)
            self._done_after_id = None

        self._state = state
        self._label = label
        if not self._visible:
            self._visible = True
            self._position_window(12)
            self._win.deiconify()
            try:
                self._win.attributes("-alpha", 0.94)
            except Exception:
                pass
        self._redraw()
        if self._after_id is None:
            self._schedule_tick()

    def flash_done(self, label: str = "Done") -> None:
        if not self.enabled:
            return
        self.show_state("done", label)
        self._done_after_id = self._root.after(
            int(config.HUD_DONE_HOLD_SECONDS * 1000),
            self.minimize,
        )

    def minimize(self) -> None:
        if self._done_after_id is not None:
            self._root.after_cancel(self._done_after_id)
            self._done_after_id = None
        if self._after_id is not None:
            self._root.after_cancel(self._after_id)
            self._after_id = None
        self._state = "idle"
        self._visible = False
        self._win.withdraw()

    def _schedule_tick(self) -> None:
        if not self._visible:
            self._after_id = None
            return
        self._after_id = self._root.after(22, self._on_tick)

    def _on_tick(self) -> None:
        self._after_id = None
        if not self._visible:
            return
        now = time.monotonic()
        dt = min(max(now - self._last_tick, 0.005), 0.06)
        self._last_tick = now
        self._phase += dt

        if self._state == "recording":
            levels = self._levels_provider()
            if not levels or len(levels) != self._bar_count:
                levels = [0.02] * self._bar_count
            for i in range(self._bar_count):
                center_dist = abs(i - (self._bar_count - 1) / 2.0) / max(1.0, self._bar_count / 2.0)
                idle_ripple = (0.02 + 0.015 * math.sin(self._phase * 4.2 - i * 0.6)) * (1.0 - 0.35 * center_dist)
                target = max(idle_ripple, levels[i])
                alpha = 0.60 if target > self._bars[i] else 0.52
                self._bars[i] = self._bars[i] * (1.0 - alpha) + target * alpha
        elif self._state in ("loading", "processing"):
            for i in range(self._bar_count):
                center_dist = abs(i - (self._bar_count - 1) / 2.0) / max(1.0, self._bar_count / 2.0)
                wave = 0.5 + 0.5 * math.sin(self._phase * 5.0 - i * 0.58)
                target = (0.16 + 0.58 * (wave ** 1.6)) * (1.0 - 0.25 * center_dist)
                self._bars[i] = self._bars[i] * 0.68 + target * 0.32
        elif self._state == "done":
            for i in range(self._bar_count):
                self._bars[i] = self._bars[i] * 0.72 + 0.14 * 0.28

        self._redraw()
        self._schedule_tick()

    def _redraw(self) -> None:
        c = self._canvas
        c.delete("all")
        w, h = self._w, self._h
        r = h // 2

        pts = _rounded_rect_points(1, 1, w - 2, h - 2, r - 1)
        c.create_polygon(pts, smooth=True, fill=BG_CARD, outline=BORDER_CARD, width=1.2)

        # Left indicator
        cx, cy = 22.0, h / 2.0
        if self._state == "recording":
            pulse = 0.5 + 0.5 * math.sin(self._phase * 5.2)
            hr = 6.0 + 2.0 * pulse
            c.create_oval(cx - hr, cy - hr, cx + hr, cy + hr, fill="#4D1C1D", outline="")
            c.create_oval(cx - 4.2, cy - 4.2, cx + 4.2, cy + 4.2, fill=ACCENT_RED, outline="")
        elif self._state in ("loading", "processing"):
            c.create_oval(cx - 5.4, cy - 5.4, cx + 5.4, cy + 5.4, outline="#3B4252", width=1.6)
            start = -(self._phase * 280.0) % 360.0
            c.create_arc(
                cx - 5.4, cy - 5.4, cx + 5.4, cy + 5.4,
                start=start, extent=115, style="arc", outline="#6BC5FF", width=2.0,
            )
        elif self._state == "done":
            c.create_oval(cx - 6.0, cy - 6.0, cx + 6.0, cy + 6.0, fill=ACCENT_GREEN, outline="")
            c.create_line(cx - 3.0, cy + 0.3, cx - 0.8, cy + 2.6, cx + 3.2, cy - 2.3, fill="#FFFFFF", width=1.8)

        # Center label
        display_label = self._label if len(self._label) <= 19 else self._label[:18] + "…"
        c.create_text(
            38, cy, anchor="w", text=display_label, fill=TEXT_PRIMARY,
            font=(FONT_FAMILY, 10, "bold"),
        )

        # Right wave bars
        bar_w = 2.6
        bar_gap = 3.6
        total_bw = self._bar_count * bar_w + (self._bar_count - 1) * bar_gap
        start_x = w - 18.0 - total_bw
        for i, level in enumerate(self._bars):
            clamped = min(max(level, 0.0), 1.0)
            bh = 3.4 + clamped * 18.6
            bx = start_x + i * (bar_w + bar_gap)
            by = (h - bh) / 2.0
            if self._state == "recording":
                fill = "#FFFFFF" if clamped > 0.25 else "#9CA3AF"
            elif self._state in ("loading", "processing"):
                fill = "#8AD4FF"
            else:
                fill = ACCENT_GREEN
            c.create_rectangle(bx, by, bx + bar_w, by + bh, fill=fill, outline="")


class SettingsWindow:
    """Polished Apple-minimalist Preferences window for Windows & Linux."""

    def __init__(self, root: tk.Tk, on_apply: Callable[[config.AppSettings], None]) -> None:
        self._root = root
        self._on_apply = on_apply
        self._win: Optional[tk.Toplevel] = None
        self._base_settings: config.AppSettings = config.AppSettings()
        self._active_tab: int = 0
        self._saved_var: Optional[tk.StringVar] = None

    def show(self, current_settings: config.AppSettings) -> None:
        self._base_settings = current_settings.normalized()
        if self._win is not None and self._win.winfo_exists():
            self._win.deiconify()
            self._win.lift()
            self._win.focus_force()
            return

        win = tk.Toplevel(self._root)
        win.title("LocalFlow Settings")
        win.geometry("700x520")
        win.resizable(False, False)
        win.configure(bg=BG_WINDOW)
        win.protocol("WM_DELETE_WINDOW", self.close)
        self._win = win

        style = ttk.Style(win)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TCombobox", fieldbackground=BG_CARD, background=BG_CARD, foreground=TEXT_PRIMARY)

        # Sidebar
        sidebar = tk.Frame(win, width=190, bg=BG_SIDEBAR)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        tk.Label(sidebar, text="LocalFlow", bg=BG_SIDEBAR, fg=TEXT_PRIMARY, font=(FONT_FAMILY, 14, "bold")).pack(
            anchor="w", padx=18, pady=(20, 0)
        )
        tk.Label(sidebar, text="Voice Dictation", bg=BG_SIDEBAR, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9)).pack(
            anchor="w", padx=18, pady=(0, 18)
        )

        # Right area
        right = tk.Frame(win, bg=BG_WINDOW)
        right.pack(side="right", fill="both", expand=True)

        header = tk.Frame(right, bg=BG_WINDOW)
        header.pack(fill="x", padx=22, pady=(18, 10))
        self._hdr_title = tk.Label(header, text="", bg=BG_WINDOW, fg=TEXT_PRIMARY, font=(FONT_FAMILY, 15, "bold"))
        self._hdr_title.pack(anchor="w")
        self._hdr_sub = tk.Label(header, text="", bg=BG_WINDOW, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9))
        self._hdr_sub.pack(anchor="w")

        container = tk.Frame(right, bg=BG_WINDOW)
        container.pack(fill="both", expand=True, padx=22, pady=4)

        # Variables
        s = self._base_settings
        self._dict_var = tk.StringVar(value=dict(HOTKEY_OPTIONS).get(s.dictation_hotkey, "Right Control"))
        self._edit_var = tk.StringVar(value=dict(HOTKEY_OPTIONS).get(s.edit_hotkey, "Right Alt"))
        self._hud_var = tk.BooleanVar(value=s.hud_enabled)
        self._sound_var = tk.BooleanVar(value=s.sounds_enabled)
        self._launch_var = tk.BooleanVar(value=s.open_settings_on_launch)

        self._mode_var = tk.StringVar(value=s.context_override)
        self._noise_var = tk.BooleanVar(value=s.noise_reduction_enabled)
        self._smart_var = tk.BooleanVar(value=s.smart_formatting_enabled)

        self._output_var = tk.StringVar(value=s.output_mode)
        self._delay_var = tk.DoubleVar(value=round(s.type_char_delay_seconds * 1000.0))
        self._hold_var = tk.DoubleVar(value=s.min_recording_seconds)
        self._lang_var = tk.StringVar(value=dict(LANGUAGE_OPTIONS).get(s.whisper_language, "English"))
        self._saved_var = tk.StringVar(value="")

        frames: List[tk.Frame] = []
        # Tab 0: General
        f0 = tk.Frame(container, bg=BG_WINDOW)
        c1 = self._card(f0, "KEYBOARD SHORTCUTS")
        self._row_combo(c1, "Dictate (Push-to-Talk)", "Hold to speak, release to insert", self._dict_var, [t for _, t in HOTKEY_OPTIONS])
        self._row_combo(c1, "Edit Highlighted Text", "Hold while text is selected", self._edit_var, [t for _, t in HOTKEY_OPTIONS])

        c2 = self._card(f0, "APPEARANCE & SOUND")
        self._row_check(c2, "Floating Top Bar", "Shows the animated sound-wave pill while speaking", self._hud_var)
        self._row_check(c2, "Sound Effects", "Plays gentle chimes on start and finish", self._sound_var)
        self._row_check(c2, "Open Window on Startup", "Shows this window when LocalFlow launches", self._launch_var)
        frames.append(f0)

        # Tab 1: Modes
        f1 = tk.Frame(container, bg=BG_WINDOW)
        mc = self._card(f1, "WRITING MODES")
        for key, title, desc in config.DICTATION_MODES:
            row = tk.Frame(mc, bg=BG_CARD)
            row.pack(fill="x", padx=10, pady=2)
            rb = tk.Radiobutton(
                row, text=f"{title} — {desc}", variable=self._mode_var, value=key,
                bg=BG_CARD, fg=TEXT_PRIMARY, selectcolor=BG_WINDOW, activebackground=BG_CARD,
                activeforeground=TEXT_PRIMARY, font=(FONT_FAMILY, 9), anchor="w",
            )
            rb.pack(fill="x")
        cc = self._card(f1, "AUDIO & TEXT CLEANUP")
        self._row_check(cc, "Background Noise Removal", "Filters room, fan, and mic noise", self._noise_var)
        self._row_check(cc, "Smart Text Cleanup", "Removes fillers and fixes punctuation without rewording", self._smart_var)
        frames.append(f1)

        # Tab 2: Typing & Words
        f2 = tk.Frame(container, bg=BG_WINDOW)
        tc = self._card(f2, "TEXT OUTPUT & TIMING")
        orow = tk.Frame(tc, bg=BG_CARD)
        orow.pack(fill="x", padx=12, pady=6)
        tk.Label(orow, text="Output Style", bg=BG_CARD, fg=TEXT_PRIMARY, font=(FONT_FAMILY, 10, "bold")).pack(side="left")
        tk.Radiobutton(orow, text="Instant Paste", variable=self._output_var, value="paste", bg=BG_CARD, fg=TEXT_PRIMARY, selectcolor=BG_WINDOW).pack(side="right")
        tk.Radiobutton(orow, text="Typewriter", variable=self._output_var, value="typewriter", bg=BG_CARD, fg=TEXT_PRIMARY, selectcolor=BG_WINDOW).pack(side="right", padx=8)

        self._delay_lbl = tk.Label(tc, text="", bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9))
        self._row_scale(tc, "Typing Speed (ms)", self._delay_var, 0, 200, 1, self._delay_lbl, lambda v: f"{int(float(v))} ms")
        self._hold_lbl = tk.Label(tc, text="", bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9))
        self._row_scale(tc, "Minimum Hold Time (s)", self._hold_var, 0.15, 0.80, 0.05, self._hold_lbl, lambda v: f"{float(v):.2f}s")

        lc = self._card(f2, "LANGUAGE & CUSTOM WORDS")
        self._row_combo(lc, "Spoken Language", "Language you dictate in", self._lang_var, [t for _, t in LANGUAGE_OPTIONS])
        self._vocab_box = tk.Text(lc, height=3, bg=BG_WINDOW, fg=TEXT_PRIMARY, insertbackground=TEXT_PRIMARY, relief="flat", font=(FONT_FAMILY, 9))
        self._vocab_box.pack(fill="x", padx=12, pady=(2, 8))
        self._vocab_box.insert("1.0", ", ".join(s.custom_vocabulary))
        frames.append(f2)

        tab_meta = [
            ("General", "General", "Shortcuts, floating bar, and sound"),
            ("Modes", "Writing Modes", "Choose how your dictated text is styled"),
            ("Typing & Words", "Typing & Words", "Typing speed, spoken language, and custom words"),
        ]
        nav_btns: List[tk.Button] = []

        def switch(idx: int) -> None:
            self._active_tab = idx
            for i, fr in enumerate(frames):
                fr.pack_forget()
                if i == idx:
                    fr.pack(fill="both", expand=True)
            for i, btn in enumerate(nav_btns):
                btn.configure(bg=ACCENT_BLUE if i == idx else BG_SIDEBAR, fg="#FFFFFF" if i == idx else TEXT_SECONDARY)
            self._hdr_title.configure(text=tab_meta[idx][1])
            self._hdr_sub.configure(text=tab_meta[idx][2])

        for i, (tname, _h, _s) in enumerate(tab_meta):
            b = tk.Button(
                sidebar, text=f"  {tname}", anchor="w", relief="flat", bd=0, padx=12, pady=7,
                font=(FONT_FAMILY, 10, "bold"), command=lambda idx=i: switch(idx),
            )
            b.pack(fill="x", padx=12, pady=3)
            nav_btns.append(b)

        # Footer
        footer = tk.Frame(right, bg=BG_WINDOW)
        footer.pack(fill="x", padx=22, pady=12)
        tk.Button(footer, text="Reset Defaults", command=self._on_reset, bg=BG_CARD, fg=TEXT_PRIMARY, relief="flat", padx=10, pady=5).pack(side="left")
        tk.Label(footer, textvariable=self._saved_var, bg=BG_WINDOW, fg=ACCENT_GREEN, font=(FONT_FAMILY, 10, "bold")).pack(side="left", padx=12)
        tk.Button(footer, text="Save", command=self._on_save, bg=ACCENT_BLUE, fg="#FFFFFF", relief="flat", padx=14, pady=5).pack(side="right")
        tk.Button(footer, text="Done", command=self.close, bg=BG_CARD, fg=TEXT_PRIMARY, relief="flat", padx=12, pady=5).pack(side="right", padx=8)

        switch(self._active_tab)
        win.lift()
        win.focus_force()

    def _card(self, parent: tk.Frame, title: str) -> tk.Frame:
        tk.Label(parent, text=title, bg=BG_WINDOW, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 8, "bold")).pack(anchor="w", pady=(6, 3))
        card = tk.Frame(parent, bg=BG_CARD, highlightbackground=BORDER_CARD, highlightthickness=1)
        card.pack(fill="x", pady=(0, 8))
        return card

    def _row_combo(self, parent: tk.Frame, title: str, sub: str, var: tk.StringVar, values: List[str]) -> None:
        row = tk.Frame(parent, bg=BG_CARD)
        row.pack(fill="x", padx=12, pady=6)
        left = tk.Frame(row, bg=BG_CARD)
        left.pack(side="left")
        tk.Label(left, text=title, bg=BG_CARD, fg=TEXT_PRIMARY, font=(FONT_FAMILY, 10, "bold")).pack(anchor="w")
        tk.Label(left, text=sub, bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 8)).pack(anchor="w")
        ttk.Combobox(row, textvariable=var, values=values, state="readonly", width=18).pack(side="right")

    def _row_check(self, parent: tk.Frame, title: str, sub: str, var: tk.BooleanVar) -> None:
        row = tk.Frame(parent, bg=BG_CARD)
        row.pack(fill="x", padx=12, pady=5)
        left = tk.Frame(row, bg=BG_CARD)
        left.pack(side="left")
        tk.Label(left, text=title, bg=BG_CARD, fg=TEXT_PRIMARY, font=(FONT_FAMILY, 10, "bold")).pack(anchor="w")
        tk.Label(left, text=sub, bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 8)).pack(anchor="w")
        tk.Checkbutton(row, variable=var, bg=BG_CARD, selectcolor=BG_WINDOW, activebackground=BG_CARD).pack(side="right")

    def _row_scale(
        self,
        parent: tk.Frame,
        title: str,
        var: tk.DoubleVar,
        frm: float,
        to: float,
        res: float,
        lbl: tk.Label,
        fmt: Callable[[float], str],
    ) -> None:
        row = tk.Frame(parent, bg=BG_CARD)
        row.pack(fill="x", padx=12, pady=4)
        tk.Label(row, text=title, bg=BG_CARD, fg=TEXT_PRIMARY, font=(FONT_FAMILY, 10, "bold")).pack(side="left")
        lbl.pack(in_=row, side="right", padx=(6, 0))
        lbl.configure(text=fmt(var.get()))
        sc = tk.Scale(
            row, variable=var, from_=frm, to=to, resolution=res, orient="horizontal", showvalue=False,
            bg=BG_CARD, troughcolor=BG_WINDOW, highlightthickness=0, length=150,
            command=lambda val: lbl.configure(text=fmt(float(val))),
        )
        sc.pack(side="right")

    def collect_settings(self) -> config.AppSettings:
        rev_hotkey = {title: key for key, title in HOTKEY_OPTIONS}
        rev_lang = {title: key for key, title in LANGUAGE_OPTIONS}
        vocab_raw = self._vocab_box.get("1.0", "end") if hasattr(self, "_vocab_box") else ""
        vocab = [p.strip() for p in vocab_raw.replace("\n", ",").split(",") if p.strip()]
        return config.AppSettings(
            dictation_hotkey=rev_hotkey.get(self._dict_var.get(), self._base_settings.dictation_hotkey),
            edit_hotkey=rev_hotkey.get(self._edit_var.get(), self._base_settings.edit_hotkey),
            hud_enabled=bool(self._hud_var.get()),
            sounds_enabled=bool(self._sound_var.get()),
            open_settings_on_launch=bool(self._launch_var.get()),
            output_mode=self._output_var.get(),
            type_char_delay_seconds=round(float(self._delay_var.get()) / 1000.0, 3),
            min_recording_seconds=round(float(self._hold_var.get()), 2),
            noise_reduction_enabled=bool(self._noise_var.get()),
            whisper_model=self._base_settings.whisper_model,
            whisper_language=rev_lang.get(self._lang_var.get(), "en"),
            custom_vocabulary=vocab or list(config.CUSTOM_VOCABULARY),
            smart_formatting_enabled=bool(self._smart_var.get()),
            context_override=self._mode_var.get(),
            ollama_url=self._base_settings.ollama_url,
            ollama_model=self._base_settings.ollama_model,
            ollama_temperature=self._base_settings.ollama_temperature,
            ollama_keep_alive=self._base_settings.ollama_keep_alive,
        ).normalized()

    def _on_save(self) -> None:
        updated = self.collect_settings()
        self._base_settings = updated
        self._on_apply(updated)
        if self._saved_var is not None:
            self._saved_var.set("✓ Saved")

    def _on_reset(self) -> None:
        self.close()
        self.show(config.AppSettings().normalized())
        if self._saved_var is not None:
            self._saved_var.set("Defaults loaded")

    def close(self) -> None:
        if self._win is not None and self._win.winfo_exists():
            self._win.destroy()
        self._win = None


class TranscriptWindow:
    """Clean dark window displaying the most recent dictation or edit output."""

    def __init__(self, root: tk.Tk, on_copy_text: Callable[[str], None]) -> None:
        self._root = root
        self._on_copy_text = on_copy_text
        self._win: Optional[tk.Toplevel] = None

    def show(
        self,
        *,
        mode: str,
        app_name: str,
        app_category: str,
        raw_text: str,
        final_text: str,
        selected_text: Optional[str],
        audio_s: float,
        whisper_s: float,
        ollama_s: float,
        paste_s: float,
        total_s: float,
        used_llm: bool,
    ) -> None:
        if self._win is not None and self._win.winfo_exists():
            self._win.destroy()

        win = tk.Toplevel(self._root)
        win.title("LocalFlow — Last Transcript")
        win.geometry("540x420")
        win.configure(bg=BG_WINDOW)
        self._win = win

        mode_title = "Highlight-to-Edit" if mode == "edit" else "Dictation"
        tk.Label(win, text=f"{mode_title} · {app_name} ({app_category})", bg=BG_WINDOW, fg=TEXT_PRIMARY, font=(FONT_FAMILY, 13, "bold")).pack(anchor="w", padx=18, pady=(14, 2))
        tag = "Ollama" if used_llm else "Direct"
        tk.Label(
            win,
            text=f"Audio {audio_s:.2f}s · Whisper {whisper_s:.2f}s · {tag} {ollama_s:.2f}s · Output {paste_s:.2f}s · Total {total_s:.2f}s",
            bg=BG_WINDOW, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9),
        ).pack(anchor="w", padx=18, pady=(0, 10))

        for label, body in [
            ("FINAL OUTPUT", final_text),
            ("RAW TRANSCRIPT", raw_text),
        ] + ([("ORIGINAL SELECTION", selected_text)] if selected_text else []):
            tk.Label(win, text=label, bg=BG_WINDOW, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 8, "bold")).pack(anchor="w", padx=18)
            txt = tk.Text(win, height=4, bg=BG_CARD, fg=TEXT_PRIMARY, relief="flat", font=(FONT_FAMILY, 10), wrap="word")
            txt.pack(fill="x", padx=18, pady=(2, 8))
            txt.insert("1.0", body)
            txt.configure(state="disabled")

        btns = tk.Frame(win, bg=BG_WINDOW)
        btns.pack(fill="x", padx=18, pady=10)
        tk.Button(btns, text="Copy Final Output", command=lambda: self._on_copy_text(final_text), bg=ACCENT_BLUE, fg="#FFFFFF", relief="flat", padx=12, pady=5).pack(side="right")
        tk.Button(btns, text="Close", command=win.destroy, bg=BG_CARD, fg=TEXT_PRIMARY, relief="flat", padx=12, pady=5).pack(side="right", padx=8)
