@echo off
setlocal
cd /d "%~dp0\.."

python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r windows\requirements.txt

where ollama >nul 2>&1
if %errorlevel%==0 (
    echo Pulling qwen2.5:7b for local smart formatting...
    ollama pull qwen2.5:7b
) else (
    echo Ollama not found. Install from https://ollama.com and run: ollama pull qwen2.5:7b
)

echo.
echo LocalFlow Windows setup complete!
echo Run with: .venv\Scripts\python.exe windows\main.py
pause
