# LocalFlow for macOS (Apple Silicon)

100% local voice dictation powered by `mlx-whisper` (`mlx-community/whisper-large-v3-mlx`), local `Ollama` (`qwen2.5:7b`), native AppKit frosted-glass HUD & Settings UI, and `rumps`.

## Quick Setup

```bash
chmod +x macos/install.sh
./macos/install.sh
.venv/bin/python macos/main.py
```

## Required macOS Permissions

Grant access to your terminal / `.venv/bin/python3` in **System Settings → Privacy & Security**:
1. **Microphone** — Voice capture.
2. **Accessibility** — Global hotkeys, character-by-character typing, and clipboard auto-paste.
3. **Input Monitoring** — Global `Right Command` / `Right Option` key detection.

## Default Hotkeys
- **Push-to-Talk Dictation:** Hold **Right Command (`cmd_r`)**
- **Highlight-to-Edit:** Select text, hold **Right Option (`alt_r`)**, speak an instruction

Run silently in the background (for login `LaunchAgent`):
```bash
.venv/bin/python macos/main.py --background
```
