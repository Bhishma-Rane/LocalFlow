# LocalFlow for Linux (X11 & Wayland)

100% local voice dictation for Linux powered by `faster-whisper` (`large-v3`, CUDA GPU auto-detected with CPU `int8` fallback), local `Ollama` (`qwen2.5:7b`), X11/Wayland active window detection & typing, system tray (`pystray`), and a sleek floating top pill HUD + Settings GUI.

## Quick Setup

1. Install system dependencies (Debian/Ubuntu example):
   ```bash
   sudo apt install -y python3-tk portaudio19-dev xdotool xclip
   # For Wayland compositors (Sway/Hyprland/GNOME):
   # sudo apt install -y wl-clipboard wtype
   ```
2. Install Python dependencies & pull Ollama model:
   ```bash
   chmod +x linux/install.sh
   ./linux/install.sh
   .venv/bin/python linux/main.py
   ```

## Default Hotkeys
- **Push-to-Talk Dictation:** Hold **Right Control (`ctrl_r`)**
- **Highlight-to-Edit:** Select text, hold **Right Alt (`alt_r`)**, speak an instruction

Customizable anytime from the **LocalFlow** system tray icon → **Settings...** (saved to `~/.config/localflow/settings.json`).
