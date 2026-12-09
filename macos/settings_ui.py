"""Apple System Settings-style Preferences window for LocalFlow using AppKit."""

from __future__ import annotations

import logging
from typing import Callable, List, Optional, Tuple

import AppKit
import Foundation
import objc

import config

logger = logging.getLogger("localflow.settings_ui")

HOTKEY_OPTIONS: List[Tuple[str, str]] = [
    ("cmd_r", "Right Command"),
    ("alt_r", "Right Option"),
    ("cmd_l", "Left Command"),
    ("alt_l", "Left Option"),
    ("ctrl_r", "Right Control"),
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

MODE_UI_ITEMS: List[Tuple[str, str, str, str]] = [
    ("auto", "wand.and.stars", "Auto (By App)", "Adapts to Messages, Email, Notes, or Code automatically"),
    ("casual", "face.smiling", "Casual", "Natural, relaxed wording with light punctuation cleanup"),
    ("messages", "message.fill", "Messages", "Short, friendly chat replies with clean line breaks"),
    ("email", "envelope.fill", "Email", "Clean greetings, paragraphs, and sign-offs"),
    ("notes", "note.text", "Notes & Lists", "Clear paragraphs and bullet points for spoken lists"),
    ("code", "chevron.left.forwardslash.chevron.right", "Code & Technical", "Preserves technical terms, commands, and developer names"),
    ("raw", "text.quote", "Direct (No AI)", "Exact speech-to-text output without AI edits"),
]

SIDEBAR_TABS: List[Tuple[str, str, str, str]] = [
    ("General", "gearshape.fill", "General", "Shortcuts, floating bar, and sound"),
    ("Modes", "sparkles", "Writing Modes", "Choose how your dictated text is styled"),
    ("Typing & Words", "keyboard", "Typing & Words", "Typing speed, spoken language, and custom words"),
]


class _SettingsTarget(AppKit.NSObject):
    """Objective-C action target routing controls back to SettingsWindow."""

    def initWithOwner_(self, owner: "SettingsWindow"):  # noqa: N802
        self = objc.super(_SettingsTarget, self).init()
        if self is None:
            return None
        self._owner = owner
        return self

    def selectSidebarTab_(self, sender: AppKit.NSButton) -> None:  # noqa: N802
        self._owner._switch_tab(int(sender.tag()))

    def selectModeRow_(self, sender: AppKit.NSButton) -> None:  # noqa: N802
        self._owner._select_mode_index(int(sender.tag()))

    def charDelayChanged_(self, sender: AppKit.NSSlider) -> None:  # noqa: N802
        self._owner._update_char_delay_label(float(sender.doubleValue()))

    def minHoldChanged_(self, sender: AppKit.NSSlider) -> None:  # noqa: N802
        self._owner._update_min_hold_label(float(sender.doubleValue()))

    def saveClicked_(self, _sender: object) -> None:  # noqa: N802
        self._owner._on_save()

    def resetClicked_(self, _sender: object) -> None:  # noqa: N802
        self._owner._on_reset()

    def doneClicked_(self, _sender: object) -> None:  # noqa: N802
        self._owner.close()


class SettingsWindow:
    """Native translucent Apple System Settings-style Preferences window."""

    WINDOW_W = 700.0
    WINDOW_H = 520.0
    SIDEBAR_W = 196.0

    def __init__(self, on_apply: Callable[[config.AppSettings], None]) -> None:
        self._on_apply = on_apply
        self._window: Optional[AppKit.NSWindow] = None
        self._target: Optional[_SettingsTarget] = None
        self._active_tab: int = 0
        self._base_settings: config.AppSettings = config.AppSettings()

        self._sidebar_rows: List[Tuple[AppKit.NSView, AppKit.NSImageView, AppKit.NSTextField]] = []
        self._tab_views: List[AppKit.NSView] = []
        self._header_title: Optional[AppKit.NSTextField] = None
        self._header_subtitle: Optional[AppKit.NSTextField] = None
        self._saved_badge: Optional[AppKit.NSTextField] = None

        # General Controls
        self._dictation_popup: Optional[AppKit.NSPopUpButton] = None
        self._edit_popup: Optional[AppKit.NSPopUpButton] = None
        self._hud_switch: Optional[AppKit.NSSwitch] = None
        self._sounds_switch: Optional[AppKit.NSSwitch] = None
        self._launch_settings_switch: Optional[AppKit.NSSwitch] = None

        # Mode Controls
        self._selected_mode_key: str = "auto"
        self._mode_rows: List[Tuple[str, AppKit.NSView, AppKit.NSImageView, AppKit.NSImageView]] = []
        self._smart_format_switch: Optional[AppKit.NSSwitch] = None
        self._noise_reduction_switch: Optional[AppKit.NSSwitch] = None

        # Typing & Words Controls
        self._output_seg: Optional[AppKit.NSSegmentedControl] = None
        self._char_delay_slider: Optional[AppKit.NSSlider] = None
        self._char_delay_value: Optional[AppKit.NSTextField] = None
        self._min_hold_slider: Optional[AppKit.NSSlider] = None
        self._min_hold_value: Optional[AppKit.NSTextField] = None
        self._language_popup: Optional[AppKit.NSPopUpButton] = None
        self._vocab_textview: Optional[AppKit.NSTextView] = None

    # ------------------------------------------------------------------
    # UI Primitives (Apple-aligned geometry)
    # ------------------------------------------------------------------
    def _label(
        self,
        frame: AppKit.NSRect,
        text: str,
        size: float = 13.0,
        weight: float = AppKit.NSFontWeightRegular,
        alpha: float = 0.92,
        align: int = AppKit.NSTextAlignmentLeft,
    ) -> AppKit.NSTextField:
        field = AppKit.NSTextField.labelWithString_(text)
        field.setFrame_(frame)
        field.setFont_(AppKit.NSFont.systemFontOfSize_weight_(size, weight))
        field.setTextColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, alpha))
        field.setAlignment_(align)
        field.setLineBreakMode_(AppKit.NSLineBreakByTruncatingTail)
        return field

    def _popup(self, frame: AppKit.NSRect, options: List[Tuple[str, str]], selected_key: str) -> AppKit.NSPopUpButton:
        popup = AppKit.NSPopUpButton.alloc().initWithFrame_pullsDown_(frame, False)
        selected_idx = 0
        for idx, (key, title) in enumerate(options):
            popup.addItemWithTitle_(title)
            if key == selected_key:
                selected_idx = idx
        popup.selectItemAtIndex_(selected_idx)
        return popup

    def _card(self, frame: AppKit.NSRect) -> AppKit.NSView:
        card = AppKit.NSView.alloc().initWithFrame_(frame)
        card.setWantsLayer_(True)
        layer = card.layer()
        layer.setBackgroundColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.055).CGColor())
        layer.setBorderColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.10).CGColor())
        layer.setBorderWidth_(1.0)
        layer.setCornerRadius_(11.0)
        return card

    def _divider(self, x: float, y: float, w: float) -> AppKit.NSView:
        line = AppKit.NSView.alloc().initWithFrame_(Foundation.NSMakeRect(x, y, w, 1.0))
        line.setWantsLayer_(True)
        line.layer().setBackgroundColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.08).CGColor())
        return line

    def _make_switch(self, x: float, y: float, checked: bool) -> AppKit.NSSwitch:
        sw = AppKit.NSSwitch.alloc().initWithFrame_(Foundation.NSMakeRect(x, y, 38.0, 22.0))
        sw.setState_(AppKit.NSControlStateValueOn if checked else AppKit.NSControlStateValueOff)
        return sw

    def _symbol_view(self, frame: AppKit.NSRect, symbol_name: str, point_size: float = 13.5) -> AppKit.NSImageView:
        iv = AppKit.NSImageView.alloc().initWithFrame_(frame)
        iv.setImageScaling_(AppKit.NSImageScaleProportionallyDown)
        iv.setImageAlignment_(AppKit.NSImageAlignCenter)
        img = AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_(symbol_name, symbol_name)
        if img is not None:
            if hasattr(AppKit, "NSImageSymbolConfiguration"):
                cfg = AppKit.NSImageSymbolConfiguration.configurationWithPointSize_weight_(
                    point_size, AppKit.NSFontWeightMedium
                )
                img = img.imageWithSymbolConfiguration_(cfg)
            img.setTemplate_(True)
            iv.setImage_(img)
        iv.setContentTintColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.85))
        return iv

    def _make_sidebar_row(self, idx: int, y: float, title: str, symbol: str) -> AppKit.NSView:
        row_w = self.SIDEBAR_W - 24.0
        row_h = 34.0
        row = AppKit.NSView.alloc().initWithFrame_(Foundation.NSMakeRect(12.0, y, row_w, row_h))
        row.setWantsLayer_(True)
        row.layer().setCornerRadius_(8.0)

        icon = self._symbol_view(Foundation.NSMakeRect(10.0, (row_h - 18.0) / 2.0, 18.0, 18.0), symbol, 13.5)
        lbl = self._label(
            Foundation.NSMakeRect(34.0, (row_h - 17.0) / 2.0, row_w - 42.0, 17.0),
            title,
            13.0,
            AppKit.NSFontWeightMedium,
            0.88,
        )
        hit = AppKit.NSButton.alloc().initWithFrame_(Foundation.NSMakeRect(0.0, 0.0, row_w, row_h))
        hit.setTransparent_(True)
        hit.setTitle_("")
        hit.setTag_(idx)
        hit.setTarget_(self._target)
        hit.setAction_("selectSidebarTab:")

        row.addSubview_(icon)
        row.addSubview_(lbl)
        row.addSubview_(hit)
        self._sidebar_rows.append((row, icon, lbl))
        return row

    # ------------------------------------------------------------------
    # Show / Close / Tab Switching
    # ------------------------------------------------------------------
    def show(self, current_settings: config.AppSettings) -> None:
        """Build and present the Preferences window populated with current_settings."""
        if self._window is not None:
            self._window.close()
            self._window = None

        self._base_settings = current_settings.normalized()
        self._selected_mode_key = self._base_settings.context_override
        self._sidebar_rows = []
        self._tab_views = []
        self._mode_rows = []
        self._target = _SettingsTarget.alloc().initWithOwner_(self)

        style = (
            AppKit.NSWindowStyleMaskTitled
            | AppKit.NSWindowStyleMaskClosable
            | AppKit.NSWindowStyleMaskFullSizeContentView
        )
        win = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            Foundation.NSMakeRect(0.0, 0.0, self.WINDOW_W, self.WINDOW_H),
            style,
            AppKit.NSBackingStoreBuffered,
            False,
        )
        win.setTitle_("")
        win.setTitlebarAppearsTransparent_(True)
        win.setReleasedWhenClosed_(False)
        win.setAppearance_(AppKit.NSAppearance.appearanceNamed_(AppKit.NSAppearanceNameVibrantDark))
        win.center()

        root = AppKit.NSView.alloc().initWithFrame_(
            Foundation.NSMakeRect(0.0, 0.0, self.WINDOW_W, self.WINDOW_H)
        )

        # Left Translucent Sidebar
        sidebar = AppKit.NSVisualEffectView.alloc().initWithFrame_(
            Foundation.NSMakeRect(0.0, 0.0, self.SIDEBAR_W, self.WINDOW_H)
        )
        sidebar.setMaterial_(AppKit.NSVisualEffectMaterialSidebar)
        sidebar.setBlendingMode_(AppKit.NSVisualEffectBlendingModeBehindWindow)
        sidebar.setState_(AppKit.NSVisualEffectStateActive)
        sidebar.setAppearance_(AppKit.NSAppearance.appearanceNamed_(AppKit.NSAppearanceNameVibrantDark))

        sidebar.addSubview_(
            self._label(
                Foundation.NSMakeRect(20.0, self.WINDOW_H - 64.0, self.SIDEBAR_W - 30.0, 20.0),
                "LocalFlow",
                15.5,
                AppKit.NSFontWeightSemibold,
                0.96,
            )
        )
        sidebar.addSubview_(
            self._label(
                Foundation.NSMakeRect(20.0, self.WINDOW_H - 82.0, self.SIDEBAR_W - 30.0, 15.0),
                "Voice Dictation",
                11.5,
                AppKit.NSFontWeightRegular,
                0.50,
            )
        )

        row_y = self.WINDOW_H - 132.0
        for idx, (title, symbol, _hdr, _sub) in enumerate(SIDEBAR_TABS):
            sidebar.addSubview_(self._make_sidebar_row(idx, row_y, title, symbol))
            row_y -= 40.0

        root.addSubview_(sidebar)

        # Vertical Sidebar Divider
        vsep = AppKit.NSView.alloc().initWithFrame_(
            Foundation.NSMakeRect(self.SIDEBAR_W, 0.0, 1.0, self.WINDOW_H)
        )
        vsep.setWantsLayer_(True)
        vsep.layer().setBackgroundColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.10).CGColor())
        root.addSubview_(vsep)

        # Right Detail Pane
        detail_w = self.WINDOW_W - self.SIDEBAR_W - 1.0
        detail = AppKit.NSVisualEffectView.alloc().initWithFrame_(
            Foundation.NSMakeRect(self.SIDEBAR_W + 1.0, 0.0, detail_w, self.WINDOW_H)
        )
        detail.setMaterial_(AppKit.NSVisualEffectMaterialPopover)
        detail.setBlendingMode_(AppKit.NSVisualEffectBlendingModeBehindWindow)
        detail.setState_(AppKit.NSVisualEffectStateActive)
        detail.setAppearance_(AppKit.NSAppearance.appearanceNamed_(AppKit.NSAppearanceNameVibrantDark))

        pad = 24.0
        inner_w = detail_w - pad * 2
        self._header_title = self._label(
            Foundation.NSMakeRect(pad, self.WINDOW_H - 54.0, inner_w, 24.0),
            "",
            18.5,
            AppKit.NSFontWeightSemibold,
            0.96,
        )
        self._header_subtitle = self._label(
            Foundation.NSMakeRect(pad, self.WINDOW_H - 74.0, inner_w, 16.0),
            "",
            11.5,
            AppKit.NSFontWeightRegular,
            0.55,
        )
        detail.addSubview_(self._header_title)
        detail.addSubview_(self._header_subtitle)

        # Tab Container Area
        pane_rect = Foundation.NSMakeRect(0.0, 58.0, detail_w, self.WINDOW_H - 144.0)
        self._build_general_tab(detail, pane_rect, pad, inner_w, self._base_settings)
        self._build_modes_tab(detail, pane_rect, pad, inner_w, self._base_settings)
        self._build_typing_tab(detail, pane_rect, pad, inner_w, self._base_settings)

        # Footer Bar (Save keeps window open; Done closes)
        detail.addSubview_(self._divider(0.0, 56.0, detail_w))

        reset_btn = AppKit.NSButton.buttonWithTitle_target_action_(
            "Reset Defaults", self._target, "resetClicked:"
        )
        reset_btn.setBezelStyle_(AppKit.NSBezelStyleRounded)
        reset_btn.setFrame_(Foundation.NSMakeRect(pad, 13.0, 118.0, 30.0))
        detail.addSubview_(reset_btn)

        self._saved_badge = self._label(
            Foundation.NSMakeRect(pad + 128.0, 19.0, 120.0, 18.0),
            "",
            12.0,
            AppKit.NSFontWeightMedium,
            0.95,
        )
        self._saved_badge.setTextColor_(
            AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(0.22, 0.86, 0.42, 1.0)
        )
        detail.addSubview_(self._saved_badge)

        save_btn = AppKit.NSButton.buttonWithTitle_target_action_(
            "Save", self._target, "saveClicked:"
        )
        save_btn.setBezelStyle_(AppKit.NSBezelStyleRounded)
        save_btn.setKeyEquivalent_("\r")
        save_btn.setFrame_(Foundation.NSMakeRect(detail_w - pad - 92.0, 13.0, 92.0, 30.0))
        detail.addSubview_(save_btn)

        done_btn = AppKit.NSButton.buttonWithTitle_target_action_(
            "Done", self._target, "doneClicked:"
        )
        done_btn.setBezelStyle_(AppKit.NSBezelStyleRounded)
        done_btn.setKeyEquivalent_("\x1b")
        done_btn.setFrame_(Foundation.NSMakeRect(detail_w - pad - 180.0, 13.0, 80.0, 30.0))
        detail.addSubview_(done_btn)

        root.addSubview_(detail)
        win.setContentView_(root)
        self._window = win
        self._switch_tab(self._active_tab)

        AppKit.NSRunningApplication.currentApplication().activateWithOptions_(
            AppKit.NSApplicationActivateAllWindows | AppKit.NSApplicationActivateIgnoringOtherApps
        )
        win.orderFrontRegardless()
        win.makeKeyAndOrderFront_(None)

    def close(self) -> None:
        if self._window is not None:
            self._window.close()
            self._window = None

    def _switch_tab(self, index: int) -> None:
        index = max(0, min(index, len(self._tab_views) - 1))
        self._active_tab = index

        for i, view in enumerate(self._tab_views):
            view.setHidden_(i != index)

        for i, (row, icon, lbl) in enumerate(self._sidebar_rows):
            if i == index:
                row.layer().setBackgroundColor_(
                    AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(0.04, 0.52, 1.0, 0.36).CGColor()
                )
                icon.setContentTintColor_(AppKit.NSColor.whiteColor())
                lbl.setTextColor_(AppKit.NSColor.whiteColor())
            else:
                row.layer().setBackgroundColor_(AppKit.NSColor.clearColor().CGColor())
                icon.setContentTintColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.72))
                lbl.setTextColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.80))

        if self._header_title is not None and self._header_subtitle is not None:
            _title, _sym, hdr, sub = SIDEBAR_TABS[index]
            self._header_title.setStringValue_(hdr)
            self._header_subtitle.setStringValue_(sub)

    # ------------------------------------------------------------------
    # Tab Builders
    # ------------------------------------------------------------------
    def _build_general_tab(
        self,
        parent: AppKit.NSView,
        rect: AppKit.NSRect,
        pad: float,
        w: float,
        s: config.AppSettings,
    ) -> None:
        view = AppKit.NSView.alloc().initWithFrame_(rect)
        h = rect.size.height

        view.addSubview_(
            self._label(
                Foundation.NSMakeRect(pad, h - 22.0, w, 16.0),
                "KEYBOARD SHORTCUTS",
                11.0,
                AppKit.NSFontWeightSemibold,
                0.52,
            )
        )
        card1 = self._card(Foundation.NSMakeRect(pad, h - 134.0, w, 106.0))
        # Row 1 (y: 53..106)
        card1.addSubview_(self._label(Foundation.NSMakeRect(14.0, 77.0, 210.0, 17.0), "Dictate (Push-to-Talk)"))
        card1.addSubview_(
            self._label(
                Foundation.NSMakeRect(14.0, 61.0, 220.0, 14.0),
                "Hold this key to speak, release to insert text",
                11.0,
                AppKit.NSFontWeightRegular,
                0.50,
            )
        )
        self._dictation_popup = self._popup(
            Foundation.NSMakeRect(w - 196.0, 66.0, 182.0, 26.0),
            HOTKEY_OPTIONS,
            s.dictation_hotkey,
        )
        card1.addSubview_(self._dictation_popup)
        card1.addSubview_(self._divider(14.0, 53.0, w - 28.0))

        # Row 2 (y: 0..53)
        card1.addSubview_(self._label(Foundation.NSMakeRect(14.0, 24.0, 210.0, 17.0), "Edit Highlighted Text"))
        card1.addSubview_(
            self._label(
                Foundation.NSMakeRect(14.0, 8.0, 230.0, 14.0),
                "Select text first, hold this key and say an edit",
                11.0,
                AppKit.NSFontWeightRegular,
                0.50,
            )
        )
        self._edit_popup = self._popup(
            Foundation.NSMakeRect(w - 196.0, 13.0, 182.0, 26.0),
            HOTKEY_OPTIONS,
            s.edit_hotkey,
        )
        card1.addSubview_(self._edit_popup)
        view.addSubview_(card1)

        view.addSubview_(
            self._label(
                Foundation.NSMakeRect(pad, h - 166.0, w, 16.0),
                "APPEARANCE & SOUND",
                11.0,
                AppKit.NSFontWeightSemibold,
                0.52,
            )
        )
        card2 = self._card(Foundation.NSMakeRect(pad, h - 332.0, w, 160.0))

        # Row 1
        card2.addSubview_(self._label(Foundation.NSMakeRect(14.0, 128.0, 260.0, 17.0), "Floating Top Bar"))
        card2.addSubview_(
            self._label(
                Foundation.NSMakeRect(14.0, 112.0, 310.0, 14.0),
                "Shows the animated sound-wave pill at the top while speaking",
                11.0,
                AppKit.NSFontWeightRegular,
                0.50,
            )
        )
        self._hud_switch = self._make_switch(w - 54.0, 118.0, s.hud_enabled)
        card2.addSubview_(self._hud_switch)
        card2.addSubview_(self._divider(14.0, 105.0, w - 28.0))

        # Row 2
        card2.addSubview_(self._label(Foundation.NSMakeRect(14.0, 75.0, 260.0, 17.0), "Sound Effects"))
        card2.addSubview_(
            self._label(
                Foundation.NSMakeRect(14.0, 59.0, 310.0, 14.0),
                "Plays gentle chimes when recording starts and finishes",
                11.0,
                AppKit.NSFontWeightRegular,
                0.50,
            )
        )
        self._sounds_switch = self._make_switch(w - 54.0, 65.0, s.sounds_enabled)
        card2.addSubview_(self._sounds_switch)
        card2.addSubview_(self._divider(14.0, 52.0, w - 28.0))

        # Row 3
        card2.addSubview_(self._label(Foundation.NSMakeRect(14.0, 23.0, 260.0, 17.0), "Open Window on Startup"))
        card2.addSubview_(
            self._label(
                Foundation.NSMakeRect(14.0, 7.0, 310.0, 14.0),
                "Automatically opens this settings window when LocalFlow launches",
                11.0,
                AppKit.NSFontWeightRegular,
                0.50,
            )
        )
        self._launch_settings_switch = self._make_switch(w - 54.0, 13.0, s.open_settings_on_launch)
        card2.addSubview_(self._launch_settings_switch)
        view.addSubview_(card2)

        parent.addSubview_(view)
        self._tab_views.append(view)

    def _build_modes_tab(
        self,
        parent: AppKit.NSView,
        rect: AppKit.NSRect,
        pad: float,
        w: float,
        s: config.AppSettings,
    ) -> None:
        view = AppKit.NSView.alloc().initWithFrame_(rect)
        h = rect.size.height

        row_h = 37.0
        list_h = row_h * len(MODE_UI_ITEMS)
        card = self._card(Foundation.NSMakeRect(pad, h - 6.0 - list_h, w, list_h))

        for idx, (mode_key, symbol, title, desc) in enumerate(MODE_UI_ITEMS):
            ry = list_h - (idx + 1) * row_h
            row_view = AppKit.NSView.alloc().initWithFrame_(Foundation.NSMakeRect(0.0, ry, w, row_h))
            row_view.setWantsLayer_(True)

            icon = self._symbol_view(Foundation.NSMakeRect(14.0, (row_h - 18.0) / 2.0, 18.0, 18.0), symbol, 13.0)
            row_view.addSubview_(icon)
            row_view.addSubview_(
                self._label(
                    Foundation.NSMakeRect(40.0, 18.0, w - 82.0, 15.0),
                    title,
                    12.5,
                    AppKit.NSFontWeightMedium,
                    0.94,
                )
            )
            row_view.addSubview_(
                self._label(
                    Foundation.NSMakeRect(40.0, 4.0, w - 82.0, 13.0),
                    desc,
                    10.5,
                    AppKit.NSFontWeightRegular,
                    0.52,
                )
            )

            check = self._symbol_view(
                Foundation.NSMakeRect(w - 32.0, (row_h - 18.0) / 2.0, 18.0, 18.0),
                "checkmark.circle.fill",
                14.5,
            )
            check.setContentTintColor_(AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(0.22, 0.58, 1.0, 1.0))
            row_view.addSubview_(check)

            hit = AppKit.NSButton.alloc().initWithFrame_(Foundation.NSMakeRect(0.0, 0.0, w, row_h))
            hit.setTransparent_(True)
            hit.setTitle_("")
            hit.setTag_(idx)
            hit.setTarget_(self._target)
            hit.setAction_("selectModeRow:")
            row_view.addSubview_(hit)

            card.addSubview_(row_view)
            if idx < len(MODE_UI_ITEMS) - 1:
                card.addSubview_(self._divider(40.0, ry, w - 54.0))
            self._mode_rows.append((mode_key, row_view, icon, check))

        view.addSubview_(card)
        self._refresh_mode_rows()

        # Audio & Text Cleanup Card (2 rows)
        card2_h = 100.0
        card2_y = h - 6.0 - list_h - 10.0 - card2_h
        cleanup_card = self._card(Foundation.NSMakeRect(pad, card2_y, w, card2_h))

        cleanup_card.addSubview_(
            self._label(Foundation.NSMakeRect(14.0, 72.0, 310.0, 16.0), "Background Noise Removal")
        )
        cleanup_card.addSubview_(
            self._label(
                Foundation.NSMakeRect(14.0, 56.0, 350.0, 14.0),
                "Filters out fan, AC, and room noise so speech is heard more clearly",
                11.0,
                AppKit.NSFontWeightRegular,
                0.52,
            )
        )
        self._noise_reduction_switch = self._make_switch(w - 54.0, 64.0, s.noise_reduction_enabled)
        cleanup_card.addSubview_(self._noise_reduction_switch)
        cleanup_card.addSubview_(self._divider(14.0, 50.0, w - 28.0))

        cleanup_card.addSubview_(
            self._label(Foundation.NSMakeRect(14.0, 23.0, 310.0, 16.0), "Smart Text Cleanup")
        )
        cleanup_card.addSubview_(
            self._label(
                Foundation.NSMakeRect(14.0, 7.0, 350.0, 14.0),
                "Removes 'um', 'uh', stutters, and fixes punctuation without rewording",
                11.0,
                AppKit.NSFontWeightRegular,
                0.52,
            )
        )
        self._smart_format_switch = self._make_switch(w - 54.0, 14.0, s.smart_formatting_enabled)
        cleanup_card.addSubview_(self._smart_format_switch)
        view.addSubview_(cleanup_card)

        parent.addSubview_(view)
        self._tab_views.append(view)

    def _select_mode_index(self, idx: int) -> None:
        if 0 <= idx < len(MODE_UI_ITEMS):
            self._selected_mode_key = MODE_UI_ITEMS[idx][0]
            self._refresh_mode_rows()

    def _refresh_mode_rows(self) -> None:
        for mode_key, row_view, icon, check in self._mode_rows:
            is_sel = mode_key == self._selected_mode_key
            check.setHidden_(not is_sel)
            if is_sel:
                row_view.layer().setBackgroundColor_(
                    AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(0.04, 0.52, 1.0, 0.16).CGColor()
                )
                icon.setContentTintColor_(
                    AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(0.40, 0.72, 1.0, 1.0)
                )
            else:
                row_view.layer().setBackgroundColor_(AppKit.NSColor.clearColor().CGColor())
                icon.setContentTintColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.74))

    def _build_typing_tab(
        self,
        parent: AppKit.NSView,
        rect: AppKit.NSRect,
        pad: float,
        w: float,
        s: config.AppSettings,
    ) -> None:
        view = AppKit.NSView.alloc().initWithFrame_(rect)
        h = rect.size.height

        view.addSubview_(
            self._label(
                Foundation.NSMakeRect(pad, h - 22.0, w, 16.0),
                "TEXT OUTPUT",
                11.0,
                AppKit.NSFontWeightSemibold,
                0.52,
            )
        )
        card1 = self._card(Foundation.NSMakeRect(pad, h - 186.0, w, 158.0))
        # Row 1: Output Style
        card1.addSubview_(self._label(Foundation.NSMakeRect(14.0, 127.0, 160.0, 17.0), "Output Style"))
        card1.addSubview_(
            self._label(
                Foundation.NSMakeRect(14.0, 111.0, 200.0, 14.0),
                "Typewriter leaves clipboard untouched",
                11.0,
                AppKit.NSFontWeightRegular,
                0.50,
            )
        )
        seg = AppKit.NSSegmentedControl.alloc().initWithFrame_(
            Foundation.NSMakeRect(w - 234.0, 117.0, 220.0, 26.0)
        )
        seg.setSegmentCount_(2)
        seg.setLabel_forSegment_("Typewriter", 0)
        seg.setLabel_forSegment_("Instant Paste", 1)
        seg.setWidth_forSegment_(104.0, 0)
        seg.setWidth_forSegment_(112.0, 1)
        seg.setSelectedSegment_(0 if s.output_mode == "typewriter" else 1)
        self._output_seg = seg
        card1.addSubview_(seg)
        card1.addSubview_(self._divider(14.0, 104.0, w - 28.0))

        # Row 2: Typing Speed
        card1.addSubview_(self._label(Foundation.NSMakeRect(14.0, 74.0, 190.0, 17.0), "Typing Speed"))
        card1.addSubview_(
            self._label(
                Foundation.NSMakeRect(14.0, 58.0, 205.0, 14.0),
                "Pause between each typed letter",
                11.0,
                AppKit.NSFontWeightRegular,
                0.50,
            )
        )
        delay_ms = round(s.type_char_delay_seconds * 1000.0)
        slider = AppKit.NSSlider.sliderWithValue_minValue_maxValue_target_action_(
            delay_ms, 0.0, 200.0, self._target, "charDelayChanged:"
        )
        slider.setFrame_(Foundation.NSMakeRect(w - 234.0, 67.0, 126.0, 20.0))
        self._char_delay_slider = slider
        card1.addSubview_(slider)

        self._char_delay_value = self._label(
            Foundation.NSMakeRect(w - 104.0, 68.0, 90.0, 17.0),
            "",
            12.0,
            AppKit.NSFontWeightMedium,
            0.85,
            AppKit.NSTextAlignmentRight,
        )
        card1.addSubview_(self._char_delay_value)
        self._update_char_delay_label(float(delay_ms))
        card1.addSubview_(self._divider(14.0, 51.0, w - 28.0))

        # Row 3: Hold Threshold
        card1.addSubview_(self._label(Foundation.NSMakeRect(14.0, 23.0, 190.0, 17.0), "Minimum Hold Time"))
        card1.addSubview_(
            self._label(
                Foundation.NSMakeRect(14.0, 7.0, 210.0, 14.0),
                "Ignores quick accidental key taps",
                11.0,
                AppKit.NSFontWeightRegular,
                0.50,
            )
        )
        hold_slider = AppKit.NSSlider.sliderWithValue_minValue_maxValue_target_action_(
            s.min_recording_seconds, 0.15, 0.80, self._target, "minHoldChanged:"
        )
        hold_slider.setFrame_(Foundation.NSMakeRect(w - 234.0, 16.0, 152.0, 20.0))
        self._min_hold_slider = hold_slider
        card1.addSubview_(hold_slider)

        self._min_hold_value = self._label(
            Foundation.NSMakeRect(w - 78.0, 17.0, 64.0, 17.0),
            "",
            12.0,
            AppKit.NSFontWeightMedium,
            0.85,
            AppKit.NSTextAlignmentRight,
        )
        card1.addSubview_(self._min_hold_value)
        self._update_min_hold_label(s.min_recording_seconds)
        view.addSubview_(card1)

        # Language & Custom Words
        view.addSubview_(
            self._label(
                Foundation.NSMakeRect(pad, h - 216.0, w, 16.0),
                "LANGUAGE & CUSTOM WORDS",
                11.0,
                AppKit.NSFontWeightSemibold,
                0.52,
            )
        )
        card2 = self._card(Foundation.NSMakeRect(pad, h - 360.0, w, 138.0))
        card2.addSubview_(self._label(Foundation.NSMakeRect(14.0, 104.0, 160.0, 17.0), "Spoken Language"))
        self._language_popup = self._popup(
            Foundation.NSMakeRect(w - 196.0, 99.0, 182.0, 26.0),
            LANGUAGE_OPTIONS,
            s.whisper_language,
        )
        card2.addSubview_(self._language_popup)
        card2.addSubview_(self._divider(14.0, 92.0, w - 28.0))

        card2.addSubview_(
            self._label(
                Foundation.NSMakeRect(14.0, 72.0, w - 28.0, 14.0),
                "Names, acronyms, or terms to spell accurately (comma-separated):",
                11.0,
                AppKit.NSFontWeightRegular,
                0.52,
            )
        )
        scroll = AppKit.NSScrollView.alloc().initWithFrame_(
            Foundation.NSMakeRect(12.0, 8.0, w - 24.0, 60.0)
        )
        scroll.setHasVerticalScroller_(True)
        scroll.setDrawsBackground_(False)
        scroll.setBorderType_(AppKit.NSNoBorder)

        tv = AppKit.NSTextView.alloc().initWithFrame_(Foundation.NSMakeRect(0.0, 0.0, w - 24.0, 60.0))
        tv.setDrawsBackground_(False)
        tv.setFont_(AppKit.NSFont.systemFontOfSize_(12.0))
        tv.setTextColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.90))
        tv.setInsertionPointColor_(AppKit.NSColor.whiteColor())
        tv.setString_(", ".join(s.custom_vocabulary))
        scroll.setDocumentView_(tv)
        self._vocab_textview = tv
        card2.addSubview_(scroll)
        view.addSubview_(card2)

        parent.addSubview_(view)
        self._tab_views.append(view)

    # ------------------------------------------------------------------
    # Live Readouts & Save / Reset
    # ------------------------------------------------------------------
    def _update_char_delay_label(self, delay_ms: float) -> None:
        if self._char_delay_value is not None:
            ms_int = int(round(delay_ms))
            if ms_int == 0:
                tag = "Instant"
            elif ms_int <= 25:
                tag = "Fast"
            elif ms_int <= 80:
                tag = "Medium"
            else:
                tag = "Slow"
            self._char_delay_value.setStringValue_(f"{tag} · {ms_int} ms")

    def _update_min_hold_label(self, seconds: float) -> None:
        if self._min_hold_value is not None:
            self._min_hold_value.setStringValue_(f"{seconds:.2f}s")

    def collect_settings(self) -> config.AppSettings:
        """Read current UI control states into an AppSettings instance."""
        vocab_raw = str(self._vocab_textview.string()) if self._vocab_textview is not None else ""
        vocab_list = [part.strip() for part in vocab_raw.replace("\n", ",").split(",") if part.strip()]

        dict_idx = self._dictation_popup.indexOfSelectedItem() if self._dictation_popup else 0
        edit_idx = self._edit_popup.indexOfSelectedItem() if self._edit_popup else 1
        lang_idx = self._language_popup.indexOfSelectedItem() if self._language_popup else 0

        delay_ms = float(self._char_delay_slider.doubleValue()) if self._char_delay_slider else 20.0

        return config.AppSettings(
            dictation_hotkey=HOTKEY_OPTIONS[max(0, dict_idx)][0],
            edit_hotkey=HOTKEY_OPTIONS[max(0, edit_idx)][0],
            hud_enabled=(
                self._hud_switch.state() == AppKit.NSControlStateValueOn if self._hud_switch else True
            ),
            sounds_enabled=(
                self._sounds_switch.state() == AppKit.NSControlStateValueOn if self._sounds_switch else True
            ),
            open_settings_on_launch=(
                self._launch_settings_switch.state() == AppKit.NSControlStateValueOn
                if self._launch_settings_switch
                else True
            ),
            output_mode=(
                "typewriter" if (self._output_seg and self._output_seg.selectedSegment() == 0) else "paste"
            ),
            type_char_delay_seconds=round(delay_ms / 1000.0, 3),
            min_recording_seconds=(
                round(float(self._min_hold_slider.doubleValue()), 2) if self._min_hold_slider else 0.30
            ),
            noise_reduction_enabled=(
                self._noise_reduction_switch.state() == AppKit.NSControlStateValueOn
                if self._noise_reduction_switch
                else True
            ),
            whisper_model=self._base_settings.whisper_model,
            whisper_language=LANGUAGE_OPTIONS[max(0, lang_idx)][0],
            custom_vocabulary=vocab_list or list(config.CUSTOM_VOCABULARY),
            smart_formatting_enabled=(
                self._smart_format_switch.state() == AppKit.NSControlStateValueOn
                if self._smart_format_switch
                else True
            ),
            context_override=self._selected_mode_key,
            ollama_url=self._base_settings.ollama_url,
            ollama_model=self._base_settings.ollama_model,
            ollama_temperature=self._base_settings.ollama_temperature,
            ollama_keep_alive=self._base_settings.ollama_keep_alive,
        ).normalized()

    def _on_save(self) -> None:
        updated = self.collect_settings()
        self._base_settings = updated
        self._on_apply(updated)
        if self._saved_badge is not None:
            self._saved_badge.setStringValue_("✓ Saved")

    def _on_reset(self) -> None:
        defaults = config.AppSettings().normalized()
        self.show(defaults)
        if self._saved_badge is not None:
            self._saved_badge.setStringValue_("Defaults loaded")
