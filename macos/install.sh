#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r macos/requirements.txt

if command -v ollama >/dev/null 2>&1; then
  echo "Pulling qwen2.5:7b for local smart formatting..."
  ollama pull qwen2.5:7b || true
else
  echo "Ollama not found. Install from https://ollama.com and run: ollama pull qwen2.5:7b"
fi

echo ""
echo "LocalFlow macOS setup complete!"
echo "Run with: .venv/bin/python macos/main.py"
