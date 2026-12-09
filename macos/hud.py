"""Apple-minimalist floating top pill HUD and native transcript viewer using AppKit."""

from __future__ import annotations

import logging
import math
import time
from typing import Callable, List, Optional

import AppKit
import Foundation
import objc
import Quartz

import config

logger = logging.getLogger("localflow.hud")


def _active_screen() -> Optional[AppKit.NSScreen]:
    """Return the NSScreen currently containing the mouse cursor, or mainScreen."""
    screens = AppKit.NSScreen.screens() or []
    mouse_loc = AppKit.NSEvent.mouseLocation()
    for screen in screens:
        frame = screen.frame()
        if (
            frame.origin.x <= mouse_loc.x <= frame.origin.x + frame.size.width
            and frame.origin.y <= mouse_loc.y <= frame.origin.y + frame.size.height
        ):
            return screen
    return AppKit.NSScreen.mainScreen() or (screens[0] if screens else None)


class _HUDCanvasView(AppKit.NSView):
    """Custom Quartz/AppKit view drawing the pill border, status indicator, label, and wave bars."""

    def initWithFrame_barCount_(self, frame: AppKit.NSRect, bar_count: int):  # noqa: N802
        self = objc.super(_HUDCanvasView, self).initWithFrame_(frame)
        if self is None:
            return None
        self._state = "idle"  # "loading" | "recording" | "processing" | "done" | "idle"
        self._label = "LocalFlow"
        self._bar_count = max(5, int(bar_count))
        self._bars: List[float] = [0.08] * self._bar_count
        self._target_bars: List[float] = [0.08] * self._bar_count
        self._phase = 0.0
        self._last_tick = time.monotonic()
        return self

    def isFlipped(self) -> bool:  # noqa: N802
        return True

    def setState_label_(self, state: str, label: str) -> None:  # noqa: N802
        self._state = state
        self._label = label
        self.setNeedsDisplay_(True)

    def stepAnimationWithLevels_(self, live_levels: Optional[List[float]]) -> None:  # noqa: N802
        now = time.monotonic()
        dt = min(max(now - self._last_tick, 0.005), 0.05)
        self._last_tick = now
        self._phase += dt

        if self._state == "recording":
            if live_levels and len(live_levels) == self._bar_count:
                self._target_bars = list(live_levels)
            else:
                self._target_bars = [0.06] * self._bar_count

            for i in range(self._bar_count):
                # Subtle minimal resting floor so bars drop crisply during pauses
                center_dist = abs(i - (self._bar_count - 1) / 2.0) / max(1.0, self._bar_count / 2.0)
                idle_ripple = (0.02 + 0.015 * math.sin(self._phase * 4.2 - i * 0.6)) * (1.0 - 0.35 * center_dist)
                target = max(idle_ripple, self._target_bars[i])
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

        self.setNeedsDisplay_(True)

    def drawRect_(self, dirty_rect: AppKit.NSRect) -> None:  # noqa: N802, ARG002
        bounds = self.bounds()
        w = bounds.size.width
        h = bounds.size.height
        radius = h / 2.0

        # Subtle hairline glass edge
        border_rect = Foundation.NSMakeRect(0.75, 0.75, w - 1.5, h - 1.5)
        border_path = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            border_rect, radius - 0.75, radius - 0.75
        )
        AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.16).setStroke()
        border_path.setLineWidth_(1.0)
        border_path.stroke()

        # Left Status Indicator (symmetric 22px center from edge)
        dot_cx = 22.0
        dot_cy = h / 2.0

        if self._state == "recording":
            pulse = 0.5 + 0.5 * math.sin(self._phase * 5.2)
            halo_r = 6.5 + 2.2 * pulse
            halo = AppKit.NSBezierPath.bezierPathWithOvalInRect_(
                Foundation.NSMakeRect(dot_cx - halo_r, dot_cy - halo_r, halo_r * 2, halo_r * 2)
            )
            AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(1.0, 0.27, 0.23, 0.22 + 0.16 * pulse).setFill()
            halo.fill()

            core_r = 4.2
            core = AppKit.NSBezierPath.bezierPathWithOvalInRect_(
                Foundation.NSMakeRect(dot_cx - core_r, dot_cy - core_r, core_r * 2, core_r * 2)
            )
            AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(1.0, 0.27, 0.23, 1.0).setFill()
            core.fill()

        elif self._state in ("loading", "processing"):
            # Smooth Apple-style orbiting arc spinner
            arc_r = 5.4
            bg_ring = AppKit.NSBezierPath.bezierPathWithOvalInRect_(
                Foundation.NSMakeRect(dot_cx - arc_r, dot_cy - arc_r, arc_r * 2, arc_r * 2)
            )
            AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.18).setStroke()
            bg_ring.setLineWidth_(1.6)
            bg_ring.stroke()

            start_deg = -(self._phase * 280.0) % 360.0
            arc = AppKit.NSBezierPath.bezierPath()
            arc.appendBezierPathWithArcWithCenter_radius_startAngle_endAngle_clockwise_(
                Foundation.NSMakePoint(dot_cx, dot_cy),
                arc_r,
                start_deg,
                start_deg + 115.0,
                False,
            )
            AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(0.42, 0.78, 1.0, 0.95).setStroke()
            arc.setLineWidth_(1.8)
            arc.setLineCapStyle_(AppKit.NSLineCapStyleRound)
            arc.stroke()

        elif self._state == "done":
            core_r = 6.2
            badge = AppKit.NSBezierPath.bezierPathWithOvalInRect_(
                Foundation.NSMakeRect(dot_cx - core_r, dot_cy - core_r, core_r * 2, core_r * 2)
            )
            AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(0.19, 0.82, 0.35, 0.95).setFill()
            badge.fill()

            check = AppKit.NSBezierPath.bezierPath()
            check.moveToPoint_(Foundation.NSMakePoint(dot_cx - 3.0, dot_cy + 0.2))
            check.lineToPoint_(Foundation.NSMakePoint(dot_cx - 0.8, dot_cy + 2.5))
            check.lineToPoint_(Foundation.NSMakePoint(dot_cx + 3.2, dot_cy - 2.3))
            AppKit.NSColor.whiteColor().setStroke()
            check.setLineWidth_(1.6)
            check.setLineCapStyle_(AppKit.NSLineCapStyleRound)
            check.setLineJoinStyle_(AppKit.NSLineJoinStyleRound)
            check.stroke()

        # Center Status Text
        bar_w = 2.6
        bar_gap = 3.6
        total_bars_w = self._bar_count * bar_w + (self._bar_count - 1) * bar_gap
        start_x = w - 18.0 - total_bars_w
        text_x = 38.0
        text_w = max(60.0, start_x - text_x - 10.0)
        font = AppKit.NSFont.systemFontOfSize_weight_(12.5, AppKit.NSFontWeightMedium)
        para = AppKit.NSMutableParagraphStyle.alloc().init()
        para.setLineBreakMode_(AppKit.NSLineBreakByTruncatingTail)
        attrs = {
            AppKit.NSFontAttributeName: font,
            AppKit.NSForegroundColorAttributeName: AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.93),
            AppKit.NSParagraphStyleAttributeName: para,
        }
        ns_label = Foundation.NSString.stringWithString_(self._label)
        text_size = ns_label.sizeWithAttributes_(attrs)
        text_y = (h - text_size.height) / 2.0
        ns_label.drawInRect_withAttributes_(
            Foundation.NSMakeRect(text_x, text_y, text_w, text_size.height + 1.0),
            attrs,
        )

        # Right Waveform Bars
        max_bar_h = 22.0
        min_bar_h = 3.4

        for i, level in enumerate(self._bars):
            clamped = min(max(level, 0.0), 1.0)
            bh = min_bar_h + clamped * (max_bar_h - min_bar_h)
            bx = start_x + i * (bar_w + bar_gap)
            by = (h - bh) / 2.0

            if self._state == "recording":
                alpha = 0.42 + 0.54 * clamped
                color = AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, alpha)
            elif self._state in ("loading", "processing"):
                alpha = 0.35 + 0.58 * clamped
                color = AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(0.60, 0.84, 1.0, alpha)
            else:
                color = AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(0.35, 0.88, 0.50, 0.72)

            color.setFill()
            bar_path = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                Foundation.NSMakeRect(bx, by, bar_w, bh),
                bar_w / 2.0,
                bar_w / 2.0,
            )
            bar_path.fill()


class _TimerTarget(AppKit.NSObject):
    """Objective-C target bridging NSTimer callbacks to Python callables."""

    def initWithCallback_(self, callback: Callable[[], None]):  # noqa: N802
        self = objc.super(_TimerTarget, self).init()
        if self is None:
            return None
        self._callback = callback
        return self

    def onTick_(self, _timer: object) -> None:  # noqa: N802
        if self._callback is not None:
            self._callback()


class FloatingHUD:
    """Floating Apple-minimalist pill HUD anchored near the top center of the screen."""

    def __init__(
        self,
        levels_provider: Callable[[], List[float]],
        width: int = config.HUD_WIDTH,
        height: int = config.HUD_HEIGHT,
        top_offset: int = config.HUD_TOP_OFFSET,
        bar_count: int = config.HUD_BAR_COUNT,
        fps: int = config.HUD_FPS,
    ) -> None:
        self._levels_provider = levels_provider
        self._width = float(width)
        self._height = float(height)
        self._top_offset = float(top_offset)
        self._bar_count = int(bar_count)
        self._frame_interval = 1.0 / float(max(15, fps))

        self.enabled: bool = config.HUD_ENABLED_DEFAULT
        self._state: str = "idle"
        self._visible: bool = False
        self._hide_generation: int = 0
        self._timer: Optional[AppKit.NSTimer] = None
        self._done_timer: Optional[AppKit.NSTimer] = None

        self._panel: Optional[AppKit.NSPanel] = None
        self._canvas: Optional[_HUDCanvasView] = None
        self._tick_target = _TimerTarget.alloc().initWithCallback_(self._on_animation_tick)
        self._done_target = _TimerTarget.alloc().initWithCallback_(self._on_done_timeout)

    def _ensure_window(self) -> None:
        if self._panel is not None:
            return

        rect = self._target_frame(y_offset=12.0)
        style = AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel
        panel = AppKit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            rect,
            style,
            AppKit.NSBackingStoreBuffered,
            False,
        )
        panel.setLevel_(AppKit.NSStatusWindowLevel)
        panel.setCollectionBehavior_(
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
            | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
            | AppKit.NSWindowCollectionBehaviorIgnoresCycle
        )
        panel.setOpaque_(False)
        panel.setBackgroundColor_(AppKit.NSColor.clearColor())
        panel.setHasShadow_(True)
        panel.setIgnoresMouseEvents_(True)
        panel.setHidesOnDeactivate_(False)
        panel.setAlphaValue_(0.0)

        content_bounds = Foundation.NSMakeRect(0.0, 0.0, self._width, self._height)
        vev = AppKit.NSVisualEffectView.alloc().initWithFrame_(content_bounds)
        vev.setMaterial_(AppKit.NSVisualEffectMaterialHUDWindow)
        vev.setBlendingMode_(AppKit.NSVisualEffectBlendingModeBehindWindow)
        vev.setState_(AppKit.NSVisualEffectStateActive)
        vev.setAppearance_(AppKit.NSAppearance.appearanceNamed_(AppKit.NSAppearanceNameVibrantDark))
        vev.setWantsLayer_(True)
        vev.layer().setCornerRadius_(self._height / 2.0)
        vev.layer().setMasksToBounds_(True)
        vev.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable)

        canvas = _HUDCanvasView.alloc().initWithFrame_barCount_(content_bounds, self._bar_count)
        canvas.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable)
        vev.addSubview_(canvas)
        panel.setContentView_(vev)

        self._panel = panel
        self._canvas = canvas

    def _target_frame(self, y_offset: float = 0.0) -> AppKit.NSRect:
        screen = _active_screen()
        if screen is not None:
            vf = screen.visibleFrame()
            x = vf.origin.x + (vf.size.width - self._width) / 2.0
            y = vf.origin.y + vf.size.height - self._height - self._top_offset + y_offset
        else:
            x, y = 400.0, 800.0 + y_offset
        return Foundation.NSMakeRect(x, y, self._width, self._height)

    def _start_animation_timer(self) -> None:
        if self._timer is None:
            self._timer = AppKit.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                self._frame_interval,
                self._tick_target,
                "onTick:",
                None,
                True,
            )
            Foundation.NSRunLoop.currentRunLoop().addTimer_forMode_(
                self._timer,
                Foundation.NSRunLoopCommonModes,
            )

    def _stop_animation_timer(self) -> None:
        if self._timer is not None:
            self._timer.invalidate()
            self._timer = None

    def _cancel_done_timer(self) -> None:
        if self._done_timer is not None:
            self._done_timer.invalidate()
            self._done_timer = None

    def _on_animation_tick(self) -> None:
        if self._canvas is None or not self._visible:
            return
        levels = self._levels_provider() if self._state == "recording" else None
        self._canvas.stepAnimationWithLevels_(levels)

    def _on_done_timeout(self) -> None:
        self._done_timer = None
        if self._state == "done":
            self.minimize()

    def show_state(self, state: str, label: str) -> None:
        """Show or update the floating HUD pill on the main AppKit thread."""
        if not self.enabled:
            self.minimize()
            return

        self._ensure_window()
        assert self._panel is not None and self._canvas is not None

        self._cancel_done_timer()
        self._hide_generation += 1
        self._state = state
        self._canvas.setState_label_(state, label)

        target_rect = self._target_frame(y_offset=0.0)
        if not self._visible:
            self._visible = True
            tucked_rect = self._target_frame(y_offset=12.0)
            self._panel.setFrame_display_(tucked_rect, False)
            self._panel.setAlphaValue_(0.0)
            self._panel.orderFrontRegardless()

            def _animate_in(ctx: AppKit.NSAnimationContext) -> None:
                ctx.setDuration_(0.22)
                ctx.setTimingFunction_(
                    Quartz.CAMediaTimingFunction.functionWithName_(Quartz.kCAMediaTimingFunctionEaseOut)
                )
                self._panel.animator().setFrame_display_(target_rect, True)
                self._panel.animator().setAlphaValue_(1.0)

            AppKit.NSAnimationContext.runAnimationGroup_completionHandler_(_animate_in, None)
        else:
            self._panel.setFrame_display_(target_rect, True)
            self._panel.setAlphaValue_(1.0)

        self._start_animation_timer()

    def flash_done(self, label: str = "Done") -> None:
        """Briefly show a crisp completion state before smoothly minimizing."""
        if not self.enabled:
            return
        self.show_state("done", label)
        self._cancel_done_timer()
        self._done_timer = AppKit.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            config.HUD_DONE_HOLD_SECONDS,
            self._done_target,
            "onTick:",
            None,
            False,
        )

    def minimize(self) -> None:
        """Smoothly slide upward and fade out the floating HUD pill."""
        self._cancel_done_timer()
        self._state = "idle"
        if self._panel is None or not self._visible:
            self._visible = False
            self._stop_animation_timer()
            return

        self._visible = False
        self._hide_generation += 1
        expected_gen = self._hide_generation
        tucked_rect = self._target_frame(y_offset=10.0)

        def _animate_out(ctx: AppKit.NSAnimationContext) -> None:
            ctx.setDuration_(0.20)
            ctx.setTimingFunction_(
                Quartz.CAMediaTimingFunction.functionWithName_(Quartz.kCAMediaTimingFunctionEaseIn)
            )
            self._panel.animator().setFrame_display_(tucked_rect, True)
            self._panel.animator().setAlphaValue_(0.0)

        def _on_complete() -> None:
            if not self._visible and self._hide_generation == expected_gen and self._panel is not None:
                self._panel.orderOut_(None)
                self._stop_animation_timer()

        AppKit.NSAnimationContext.runAnimationGroup_completionHandler_(_animate_out, _on_complete)


class _TranscriptWindowTarget(AppKit.NSObject):
    """Handles Copy and Close button actions for TranscriptWindow."""

    def initWithCopyHandler_closeHandler_(self, on_copy: Callable[[], None], on_close: Callable[[], None]):  # noqa: N802
        self = objc.super(_TranscriptWindowTarget, self).init()
        if self is None:
            return None
        self._on_copy = on_copy
        self._on_close = on_close
        return self

    def copyClicked_(self, _sender: object) -> None:  # noqa: N802
        self._on_copy()

    def closeClicked_(self, _sender: object) -> None:  # noqa: N802
        self._on_close()


class TranscriptWindow:
    """Polished Apple-minimalist translucent window for inspecting the last transcript."""

    def __init__(self, on_copy_text: Callable[[str], None]) -> None:
        self._on_copy_text = on_copy_text
        self._window: Optional[AppKit.NSWindow] = None
        self._target: Optional[_TranscriptWindowTarget] = None
        self._current_final_text: str = ""

    def _make_label(
        self,
        frame: AppKit.NSRect,
        text: str,
        size: float,
        weight: float,
        alpha: float,
    ) -> AppKit.NSTextField:
        field = AppKit.NSTextField.labelWithString_(text)
        field.setFrame_(frame)
        field.setFont_(AppKit.NSFont.systemFontOfSize_weight_(size, weight))
        field.setTextColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, alpha))
        field.setLineBreakMode_(AppKit.NSLineBreakByTruncatingTail)
        return field

    def _make_scroll_card(self, frame: AppKit.NSRect, text: str, font_size: float) -> AppKit.NSView:
        container = AppKit.NSView.alloc().initWithFrame_(frame)
        container.setWantsLayer_(True)
        layer = container.layer()
        layer.setBackgroundColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.06).CGColor())
        layer.setBorderColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.12).CGColor())
        layer.setBorderWidth_(1.0)
        layer.setCornerRadius_(10.0)

        scroll_rect = Foundation.NSMakeRect(8.0, 8.0, frame.size.width - 16.0, frame.size.height - 16.0)
        scroll = AppKit.NSScrollView.alloc().initWithFrame_(scroll_rect)
        scroll.setHasVerticalScroller_(True)
        scroll.setDrawsBackground_(False)
        scroll.setBorderType_(AppKit.NSNoBorder)

        tv = AppKit.NSTextView.alloc().initWithFrame_(
            Foundation.NSMakeRect(0.0, 0.0, scroll_rect.size.width, scroll_rect.size.height)
        )
        tv.setEditable_(False)
        tv.setSelectable_(True)
        tv.setDrawsBackground_(False)
        tv.setFont_(AppKit.NSFont.systemFontOfSize_(font_size))
        tv.setTextColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.92))
        tv.setString_(text)
        scroll.setDocumentView_(tv)
        container.addSubview_(scroll)
        return container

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
        """Create and present the frosted-glass transcript details window."""
        if self._window is not None:
            self._window.close()
            self._window = None

        self._current_final_text = final_text
        has_selection = bool(selected_text)
        win_w = 540.0
        win_h = 460.0 if has_selection else 380.0

        style = (
            AppKit.NSWindowStyleMaskTitled
            | AppKit.NSWindowStyleMaskClosable
            | AppKit.NSWindowStyleMaskFullSizeContentView
        )
        win = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            Foundation.NSMakeRect(0.0, 0.0, win_w, win_h),
            style,
            AppKit.NSBackingStoreBuffered,
            False,
        )
        win.setTitle_("")
        win.setTitlebarAppearsTransparent_(True)
        win.setReleasedWhenClosed_(False)
        win.setAppearance_(AppKit.NSAppearance.appearanceNamed_(AppKit.NSAppearanceNameVibrantDark))
        win.center()

        vev = AppKit.NSVisualEffectView.alloc().initWithFrame_(Foundation.NSMakeRect(0.0, 0.0, win_w, win_h))
        vev.setMaterial_(AppKit.NSVisualEffectMaterialPopover)
        vev.setBlendingMode_(AppKit.NSVisualEffectBlendingModeBehindWindow)
        vev.setState_(AppKit.NSVisualEffectStateActive)
        vev.setAppearance_(AppKit.NSAppearance.appearanceNamed_(AppKit.NSAppearanceNameVibrantDark))

        pad = 22.0
        content_w = win_w - pad * 2
        y_top = win_h - 42.0

        mode_title = "Highlight-to-Edit" if mode == "edit" else "Dictation"
        vev.addSubview_(
            self._make_label(
                Foundation.NSMakeRect(pad, y_top, content_w, 22.0),
                f"{mode_title}  ·  {app_name} ({app_category})",
                16.0,
                AppKit.NSFontWeightSemibold,
                0.96,
            )
        )

        llm_tag = "Ollama" if used_llm else "Raw Fallback"
        metrics = (
            f"Audio {audio_s:.2f}s   ·   Whisper {whisper_s:.2f}s   ·   "
            f"{llm_tag} {ollama_s:.2f}s   ·   Paste {paste_s:.2f}s   ·   Total {total_s:.2f}s"
        )
        y_top -= 22.0
        vev.addSubview_(
            self._make_label(
                Foundation.NSMakeRect(pad, y_top, content_w, 18.0),
                metrics,
                11.5,
                AppKit.NSFontWeightRegular,
                0.58,
            )
        )

        # Final Output Section
        y_top -= 28.0
        vev.addSubview_(
            self._make_label(
                Foundation.NSMakeRect(pad, y_top, content_w, 16.0),
                "FINAL OUTPUT",
                10.5,
                AppKit.NSFontWeightSemibold,
                0.55,
            )
        )
        final_h = 112.0 if not has_selection else 92.0
        y_top -= final_h + 6.0
        vev.addSubview_(
            self._make_scroll_card(Foundation.NSMakeRect(pad, y_top, content_w, final_h), final_text, 13.0)
        )

        # Raw Transcript Section
        y_top -= 26.0
        vev.addSubview_(
            self._make_label(
                Foundation.NSMakeRect(pad, y_top, content_w, 16.0),
                "RAW WHISPER TRANSCRIPT" if mode != "edit" else "SPOKEN INSTRUCTION",
                10.5,
                AppKit.NSFontWeightSemibold,
                0.55,
            )
        )
        raw_h = 84.0 if not has_selection else 68.0
        y_top -= raw_h + 6.0
        vev.addSubview_(
            self._make_scroll_card(Foundation.NSMakeRect(pad, y_top, content_w, raw_h), raw_text, 12.0)
        )

        if has_selection and selected_text is not None:
            y_top -= 26.0
            vev.addSubview_(
                self._make_label(
                    Foundation.NSMakeRect(pad, y_top, content_w, 16.0),
                    "ORIGINAL SELECTION",
                    10.5,
                    AppKit.NSFontWeightSemibold,
                    0.55,
                )
            )
            sel_h = 68.0
            y_top -= sel_h + 6.0
            vev.addSubview_(
                self._make_scroll_card(Foundation.NSMakeRect(pad, y_top, content_w, sel_h), selected_text, 12.0)
            )

        # Action Buttons
        def _handle_copy() -> None:
            self._on_copy_text(self._current_final_text)

        def _handle_close() -> None:
            if self._window is not None:
                self._window.close()

        self._target = _TranscriptWindowTarget.alloc().initWithCopyHandler_closeHandler_(
            _handle_copy, _handle_close
        )

        copy_btn = AppKit.NSButton.buttonWithTitle_target_action_("Copy Final Output", self._target, "copyClicked:")
        copy_btn.setBezelStyle_(AppKit.NSBezelStyleRounded)
        copy_btn.setKeyEquivalent_("\r")
        copy_btn.setFrame_(Foundation.NSMakeRect(win_w - pad - 150.0, 16.0, 150.0, 32.0))
        vev.addSubview_(copy_btn)

        close_btn = AppKit.NSButton.buttonWithTitle_target_action_("Close", self._target, "closeClicked:")
        close_btn.setBezelStyle_(AppKit.NSBezelStyleRounded)
        close_btn.setKeyEquivalent_("\x1b")
        close_btn.setFrame_(Foundation.NSMakeRect(win_w - pad - 240.0, 16.0, 80.0, 32.0))
        vev.addSubview_(close_btn)

        win.setContentView_(vev)
        self._window = win
        AppKit.NSRunningApplication.currentApplication().activateWithOptions_(
            AppKit.NSApplicationActivateAllWindows | AppKit.NSApplicationActivateIgnoringOtherApps
        )
        win.orderFrontRegardless()
        win.makeKeyAndOrderFront_(None)
