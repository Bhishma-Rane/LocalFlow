# LocalFlow for Windows 10 / 11

100% local voice dictation for Windows powered by `faster-whisper` (`large-v3`, CUDA GPU auto-detected with CPU `int8` fallback), local `Ollama` (`qwen2.5:7b`), Win32 `SendInput` Unicode typing, system tray controls (`pystray`), and a sleek floating top pill HUD + Settings GUI.

## Quick Setup

1. Install **Python 3.10+** and **Ollama** (`ollama pull qwen2.5:7b`).
2. Run the setup script from Command Prompt or PowerShell:
   ```bat
   windows\install.bat
   .venv\Scripts\python.exe windows\main.py
   ```

## Default Hotkeys
- **Push-to-Talk Dictation:** Hold **Right Control (`ctrl_r`)**
- **Highlight-to-Edit:** Select text, hold **Right Alt (`alt_r`)**, speak an instruction

Customizable anytime from the **LocalFlow** system tray icon → **Settings...** (saved to `%USERPROFILE%\.config\localflow\settings.json`).
