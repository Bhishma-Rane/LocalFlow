# LocalFlow

**100% local, privacy-first voice dictation and smart text formatting for macOS, Windows, and Linux.**  
Inspired by Superwhisper and Wispr Flow — runs completely offline on your own hardware with zero cloud APIs.

---

## Download

- **Latest Release Page:** [Download LocalFlow v1.0.0](https://github.com/Bhishma-Rane/LocalFlow/releases/latest)
- **Direct ZIP Download:** [LocalFlow-v1.0.0.zip](https://github.com/Bhishma-Rane/LocalFlow/archive/refs/tags/v1.0.0.zip)
- **Git Clone:**
  ```bash
  git clone https://github.com/Bhishma-Rane/LocalFlow.git
  cd LocalFlow
  ```

---

## Key Features

- **Background Noise Removal & Speech Conditioning:** Pure-NumPy DSP stage (`shared/audio.py`) removes DC offset, rolls off sub-85Hz hum/fan rumble, applies adaptive spectral Wiener denoising, trims dead leading/trailing silence, and normalizes vocal loudness before transcription.
- **High-Accuracy Local Speech-to-Text:**
  - **macOS (Apple Silicon):** Full-precision `mlx-whisper` (`mlx-community/whisper-large-v3-mlx`).
  - **Windows & Linux (NVIDIA CUDA or CPU):** `faster-whisper` (`large-v3`, auto CUDA `float16` / CPU `int8`).
  - Built-in hallucination guard and customizable technical vocabulary (`initial_prompt`).
- **Faithful Smart Cleanup & Superwhisper-Style Modes (`Ollama`):** Powered by local `qwen2.5:7b` (`keep_alive="30m"`) to remove fillers (*um, uh, like, you know*) and resolve self-corrections while preserving your exact words and sentence order:
  - **Auto (By App)**, **Casual**, **Messages**, **Email**, **Notes & Lists**, **Code & Technical**, and **Direct (No AI)**.
- **Highlight-to-Edit Mode:** Select existing text in any app, hold the Edit hotkey, and speak an instruction (*"make this concise"*, *"turn into bullet points"*, *"fix grammar"*).
- **Character-by-Character Typewriter Output (or Instant Paste):** Types generated text directly into the active window without touching your clipboard (configurable delay `0–200 ms`, default `20 ms`), or uses non-destructive clipboard backup/restore `Paste`.
- **Apple-Minimalist Floating HUD & Settings GUI:** Frosted-glass top pill that pops down while speaking with live voice-reactive bobbing wave bars and minimizes away when idle, paired with a clean Settings window (`~/.config/localflow/settings.json`).

---

## Platform Folders

| Platform | Folder | Speech Engine | UI & System Integration | Setup Guide |
| :--- | :--- | :--- | :--- | :--- |
| **macOS** (Apple Silicon) | [`macos/`](macos/) | `mlx-whisper` (`whisper-large-v3-mlx`) | Native AppKit HUD/Settings, `rumps`, Quartz typing, `NSWorkspace` | [macos/README.md](macos/README.md) |
| **Windows** (10 / 11) | [`windows/`](windows/) | `faster-whisper` (`large-v3`) | `tkinter` HUD/Settings, `pystray`, Win32 `SendInput` & `GetForegroundWindow` | [windows/README.md](windows/README.md) |
| **Linux** (X11 & Wayland) | [`linux/`](linux/) | `faster-whisper` (`large-v3`) | `tkinter` HUD/Settings, `pystray`, `xdotool`/`wtype`/`wl-copy` | [linux/README.md](linux/README.md) |
| **Shared Core** | [`shared/`](shared/) | — | Audio capture, Wiener denoising, Ollama formatter, settings persistence | — |

---

## Quick Start

### 1. Install Ollama (for Smart Cleanup & Modes)
Install Ollama from [ollama.com](https://ollama.com), then pull the local model:
```bash
ollama pull qwen2.5:7b
```
*(LocalFlow still works in raw/fallback mode even if Ollama is offline.)*

### 2. Install & Run for Your OS

- **macOS (Apple Silicon):**
  ```bash
  chmod +x macos/install.sh
  ./macos/install.sh
  .venv/bin/python launch.py
  ```
  > Grant **Microphone**, **Accessibility**, and **Input Monitoring** permissions in **System Settings → Privacy & Security**.

- **Windows (10 / 11):**
  ```bat
  windows\install.bat
  .venv\Scripts\python.exe launch.py
  ```

- **Linux (X11 / Wayland):**
  ```bash
  sudo apt install -y python3-tk portaudio19-dev xdotool xclip
  chmod +x linux/install.sh
  ./linux/install.sh
  .venv/bin/python launch.py
  ```

---

## Default Hotkeys

| Platform | Push-to-Talk Dictation | Highlight-to-Edit |
| :--- | :--- | :--- |
| **macOS** | Hold **Right Command (`cmd_r`)** | Hold **Right Option (`alt_r`)** |
| **Windows / Linux** | Hold **Right Control (`ctrl_r`)** | Hold **Right Alt (`alt_r`)** |

All hotkeys, modes, typing speed, custom words, and noise removal can be customized inside **Settings...** from the menu bar / system tray icon.

---

## License

[MIT License](LICENSE)
