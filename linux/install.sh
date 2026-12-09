#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

echo "Note: On Debian/Ubuntu, ensure system audio/X11 tools are installed:"
echo "  sudo apt install -y python3-tk portaudio19-dev xdotool xclip"
echo "(On Wayland: wl-clipboard wtype)"
echo ""

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r linux/requirements.txt

if command -v ollama >/dev/null 2>&1; then
  echo "Pulling qwen2.5:7b for local smart formatting..."
  ollama pull qwen2.5:7b || true
else
  echo "Ollama not found. Install from https://ollama.com and run: ollama pull qwen2.5:7b"
fi

echo ""
echo "LocalFlow Linux setup complete!"
echo "Run with: .venv/bin/python linux/main.py"
