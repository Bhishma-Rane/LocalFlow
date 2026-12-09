"""Cross-platform defaults, prompts, modes, and persistent JSON settings for LocalFlow."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from pynput import keyboard


def default_dictation_hotkey() -> str:
    """Return the most ergonomic Push-to-Talk hotkey for the host OS."""
    return "cmd_r" if sys.platform == "darwin" else "ctrl_r"


def default_edit_hotkey() -> str:
    """Return the default Highlight-to-Edit hotkey for the host OS."""
    return "alt_r"


def build_initial_prompt(vocabulary: List[str]) -> str:
    """Build Whisper's initial_prompt from a list of custom technical terms."""
    cleaned = [term.strip() for term in vocabulary if term and term.strip()]
    if not cleaned:
        return "Accurate technical dictation."
    return "Accurate technical dictation including terms like: " + ", ".join(cleaned) + "."


def resolve_hotkey(key_name: str) -> keyboard.Key | keyboard.KeyCode:
    """Resolve a human-readable key name into a pynput Key or KeyCode."""
    normalized = key_name.strip().lower()
    special_keys: Dict[str, keyboard.Key] = {
        "alt_r": keyboard.Key.alt_r,
        "alt_l": keyboard.Key.alt_l,
        "alt": keyboard.Key.alt,
        "cmd_r": keyboard.Key.cmd_r,
        "cmd_l": keyboard.Key.cmd_l,
        "cmd": keyboard.Key.cmd,
        "ctrl_r": keyboard.Key.ctrl_r,
        "ctrl_l": keyboard.Key.ctrl_l,
        "ctrl": keyboard.Key.ctrl,
        "shift_r": keyboard.Key.shift_r,
        "shift_l": keyboard.Key.shift_l,
        "shift": keyboard.Key.shift,
        "caps_lock": keyboard.Key.caps_lock,
        "f13": keyboard.Key.f13,
        "f14": keyboard.Key.f14,
        "f15": keyboard.Key.f15,
        "f16": keyboard.Key.f16,
        "f17": keyboard.Key.f17,
        "f18": keyboard.Key.f18,
        "f19": keyboard.Key.f19,
        "f20": keyboard.Key.f20,
    }
    if normalized in special_keys:
        return special_keys[normalized]
    if len(key_name.strip()) == 1:
        return keyboard.KeyCode.from_char(key_name.strip())
    raise ValueError(f"Unsupported hotkey name: {key_name!r}")


# ---------------------------------------------------------------------------
# Hotkeys (Push-to-Talk Dictation & Highlight-to-Edit)
# ---------------------------------------------------------------------------
DICTATION_HOTKEY_NAME: str = os.getenv("LOCALFLOW_DICTATION_HOTKEY", default_dictation_hotkey())
EDIT_HOTKEY_NAME: str = os.getenv("LOCALFLOW_EDIT_HOTKEY", default_edit_hotkey())

DICTATION_HOTKEY = resolve_hotkey(DICTATION_HOTKEY_NAME)
EDIT_HOTKEY = resolve_hotkey(EDIT_HOTKEY_NAME)


# ---------------------------------------------------------------------------
# Audio Capture Settings
# ---------------------------------------------------------------------------
SAMPLE_RATE: int = 16000
CHANNELS: int = 1
DTYPE: str = "float32"
MIN_RECORDING_SECONDS: float = 0.3
SILENCE_RMS_THRESHOLD: float = 0.0015


# ---------------------------------------------------------------------------
# Speech-to-Text Engine Defaults
# ---------------------------------------------------------------------------
WHISPER_MODEL: str = os.getenv(
    "LOCALFLOW_WHISPER_MODEL",
    "mlx-community/whisper-large-v3-mlx",
)
FASTER_WHISPER_MODEL: str = os.getenv(
    "LOCALFLOW_FASTER_WHISPER_MODEL",
    "large-v3",
)
CONDITION_ON_PREVIOUS_TEXT: bool = False
_raw_lang = os.getenv("LOCALFLOW_LANGUAGE", "en").strip()
WHISPER_LANGUAGE: Optional[str] = None if _raw_lang.lower() in ("", "auto") else _raw_lang

CUSTOM_VOCABULARY: List[str] = [
    "mlx-whisper",
    "faster-whisper",
    "Apple Silicon",
    "Ollama",
    "qwen2.5:7b",
    "PyObjC",
    "NSWorkspace",
    "NSPasteboard",
    "pynput",
    "sounddevice",
    "NumPy",
    "rumps",
    "FastAPI",
    "TypeScript",
    "JavaScript",
    "Next.js",
    "React",
    "Python",
    "PostgreSQL",
    "SQLite",
    "Docker",
    "Kubernetes",
    "GitHub",
    "git rebase",
    "async/await",
    "JSON",
    "YAML",
    "REST API",
    "GraphQL",
    "CLI",
    "macOS",
    "Windows",
    "Linux",
]

INITIAL_PROMPT: str = build_initial_prompt(CUSTOM_VOCABULARY)


# ---------------------------------------------------------------------------
# Smart Formatting LLM (Local Ollama)
# ---------------------------------------------------------------------------
OLLAMA_URL: str = os.getenv("LOCALFLOW_OLLAMA_URL", "http://localhost:11434/api/generate")
OLLAMA_MODEL: str = os.getenv("LOCALFLOW_OLLAMA_MODEL", "qwen2.5:7b")
OLLAMA_TEMPERATURE: float = 0.1
OLLAMA_KEEP_ALIVE: str = "30m"
OLLAMA_TIMEOUT_SECONDS: int = 60


# ---------------------------------------------------------------------------
# Cross-Platform Active Application Category Mapping
# ---------------------------------------------------------------------------
# Tuple of (matching_bundle_or_exe_prefixes, matching_lowercase_app_names)
APP_CATEGORY_RULES: Dict[str, Tuple[Tuple[str, ...], Tuple[str, ...]]] = {
    "code": (
        (
            "com.microsoft.vscode",
            "com.todesktop.230313mzl4w4u92",  # Cursor
            "com.apple.terminal",
            "com.googlecode.iterm2",
            "com.apple.dt.xcode",
            "com.jetbrains.",
            "dev.warp.",
            "com.mitchellh.ghostty",
            "dev.zed.",
            "org.alacritty",
            "net.kovidgoyal.kitty",
            "com.github.wez.wezterm",
            "code.exe",
            "cursor.exe",
            "windowsterminal.exe",
            "wt.exe",
            "powershell.exe",
            "cmd.exe",
            "pycharm64.exe",
            "idea64.exe",
            "devenv.exe",
        ),
        (
            "visual studio code",
            "code",
            "cursor",
            "terminal",
            "iterm2",
            "iterm",
            "xcode",
            "pycharm",
            "intellij idea",
            "webstorm",
            "warp",
            "ghostty",
            "zed",
            "alacritty",
            "kitty",
            "wezterm",
            "gnome-terminal",
            "konsole",
            "xterm",
            "tilix",
            "powershell",
            "windows terminal",
        ),
    ),
    "messages": (
        (
            "com.apple.mobilesms",
            "net.whatsapp.whatsapp",
            "com.tinyspeck.slackmacgap",
            "com.hnc.discord",
            "ru.keepcoder.telegram",
            "org.whispersystems.signal-desktop",
            "com.microsoft.teams",
            "slack.exe",
            "discord.exe",
            "telegram.exe",
            "whatsapp.exe",
            "signal.exe",
            "ms-teams.exe",
            "teams.exe",
        ),
        (
            "messages",
            "whatsapp",
            "slack",
            "discord",
            "telegram",
            "signal",
            "microsoft teams",
            "element",
        ),
    ),
    "email": (
        (
            "com.apple.mail",
            "com.microsoft.outlook",
            "com.readdle.smartemail-mac",
            "com.mimestream.mimestream",
            "org.mozilla.thunderbird",
            "com.superhuman.electron",
            "olk.exe",
            "outlook.exe",
            "thunderbird.exe",
        ),
        (
            "mail",
            "microsoft outlook",
            "outlook",
            "spark",
            "mimestream",
            "thunderbird",
            "superhuman",
        ),
    ),
}

DICTATION_MODES: Tuple[Tuple[str, str, str], ...] = (
    ("auto", "Auto (By App)", "Chooses Messages, Email, Notes, or Code based on the active app"),
    ("casual", "Casual", "Natural, relaxed phrasing with light punctuation cleanup"),
    ("messages", "Messages", "Short, conversational replies with clean line breaks"),
    ("email", "Email", "Neat greetings, clear paragraphs, and clean sign-offs"),
    ("notes", "Notes & Lists", "Organized paragraphs and bullet lists when enumerating"),
    ("code", "Code & Technical", "Preserves technical names, commands, and developer phrasing"),
    ("raw", "Direct (No AI)", "Inserts exact speech recognition without AI formatting"),
)


# ---------------------------------------------------------------------------
# LLM System Prompts
# ---------------------------------------------------------------------------
BASE_DICTATION_RULES: str = """You are a faithful voice-dictation cleaner. Fix punctuation, capitalization, and obvious speech stumbles while keeping the speaker's EXACT words and sentence order.

STRICT RULES:
1. Keep the speaker's exact words, tone, and sentence order. NEVER replace words (do not swap "less" for "fewer", do not paraphrase, do not rearrange clauses).
2. Remove ONLY obvious verbal fillers ("um", "uh", "er", "ah", "you know", "like" when filler) and accidental word stutters ("I I think" -> "I think").
3. Resolve explicit spoken self-corrections, keeping only the corrected phrase ("at 3, actually no, make it 4" -> "at 4").
4. ALWAYS apply proper capitalization, apostrophes, and end punctuation (. ? !).
5. If the transcript is already clear, keep it word-for-word with only punctuation/capitalization fixed.
6. Output ONLY the final text—never quotes, XML tags, labels, or commentary.

EXAMPLES:
Input: "yeah I think we should wait until tomorrow before pushing this"
Output: Yeah, I think we should wait until tomorrow before pushing this.

Input: "meet at 3 actually no make it 430"
Output: Meet at 4:30.

Input: "can you make it make less mistakes sometimes its rearranging text when its not needed"
Output: Can you make it make less mistakes? Sometimes it's rearranging text when it's not needed."""

CATEGORY_PROMPT_ADDENDA: Dict[str, str] = {
    "casual": (
        "MODE (Casual): Keep the speaker's casual phrasing untouched. Lightly fix punctuation and capitalization only."
    ),
    "messages": (
        "MODE (Messages): Conversational chat style. Keep phrasing natural and place distinct thoughts on separate lines when appropriate."
    ),
    "email": (
        "MODE (Email): Format greetings and sign-offs neatly (e.g. 'Hi Sarah,\\n\\n...\\n\\nBest,') and separate paragraphs cleanly while keeping the speaker's exact wording."
    ),
    "notes": (
        "MODE (Notes & Lists): Clean paragraphs. Only if the speaker clearly enumerates items ('first..., second..., third...'), format them as a bulleted list while keeping the intro line."
    ),
    "code": (
        "MODE (Code & Technical): Format technical terms, library names, CLI flags, APIs, and camelCase/snake_case accurately without altering surrounding prose."
    ),
    "messaging": (
        "MODE (Messages): Conversational chat style. Keep phrasing natural and place distinct thoughts on separate lines when appropriate."
    ),
    "default": (
        "MODE (Notes & Lists): Clean paragraphs. Only if the speaker clearly enumerates items ('first..., second..., third...'), format them as a bulleted list while keeping the intro line."
    ),
}

EDIT_SYSTEM_PROMPT: str = """You are a precise text-editing assistant. The user has highlighted existing text and spoken an editing instruction.

STRICT RULES:
1. Apply the user's spoken editing instruction accurately to the selected text.
2. Preserve important facts, identifiers, and formatting unless the instruction asks to change them.
3. Output ONLY the rewritten text that should replace the selection.
4. Do NOT include explanations, conversational filler, labels, or surrounding quotes."""


# ---------------------------------------------------------------------------
# System Sounds & Clipboard Timing
# ---------------------------------------------------------------------------
SOUNDS_ENABLED_DEFAULT: bool = True
SOUND_RECORD_START: str = "/System/Library/Sounds/Tink.aiff"
SOUND_RECORD_STOP: str = "/System/Library/Sounds/Pop.aiff"
SOUND_SUCCESS: str = "/System/Library/Sounds/Glass.aiff"
SOUND_ERROR: str = "/System/Library/Sounds/Basso.aiff"

COPY_WAIT_SECONDS: float = 0.12
PASTE_RESTORE_DELAY_SECONDS: float = 0.15


# ---------------------------------------------------------------------------
# Output, Audio Cleanup & Typing Behavior
# ---------------------------------------------------------------------------
NOISE_REDUCTION_DEFAULT: bool = True
OUTPUT_MODE_DEFAULT: str = "typewriter"  # "typewriter" | "paste"
TYPE_CHAR_DELAY_SECONDS: float = 0.02


# ---------------------------------------------------------------------------
# Floating Minimalist Top HUD
# ---------------------------------------------------------------------------
HUD_ENABLED_DEFAULT: bool = True
HUD_WIDTH: int = 276
HUD_HEIGHT: int = 44
HUD_TOP_OFFSET: int = 10
HUD_BAR_COUNT: int = 11
HUD_FPS: int = 60
HUD_DONE_HOLD_SECONDS: float = 0.45


# ---------------------------------------------------------------------------
# Persistent User Settings
# ---------------------------------------------------------------------------
SETTINGS_FILE: Path = Path(os.path.expanduser("~/.config/localflow/settings.json"))


@dataclass
class AppSettings:
    """User-customizable settings persisted to JSON and editable via the Settings GUI."""

    dictation_hotkey: str = DICTATION_HOTKEY_NAME
    edit_hotkey: str = EDIT_HOTKEY_NAME
    hud_enabled: bool = HUD_ENABLED_DEFAULT
    sounds_enabled: bool = SOUNDS_ENABLED_DEFAULT
    open_settings_on_launch: bool = True

    output_mode: str = OUTPUT_MODE_DEFAULT  # "typewriter" | "paste"
    type_char_delay_seconds: float = TYPE_CHAR_DELAY_SECONDS
    min_recording_seconds: float = MIN_RECORDING_SECONDS
    noise_reduction_enabled: bool = NOISE_REDUCTION_DEFAULT

    whisper_model: str = WHISPER_MODEL if sys.platform == "darwin" else FASTER_WHISPER_MODEL
    whisper_language: str = WHISPER_LANGUAGE or "auto"
    custom_vocabulary: List[str] = field(default_factory=lambda: list(CUSTOM_VOCABULARY))

    smart_formatting_enabled: bool = True
    context_override: str = "auto"
    ollama_url: str = OLLAMA_URL
    ollama_model: str = OLLAMA_MODEL
    ollama_temperature: float = OLLAMA_TEMPERATURE
    ollama_keep_alive: str = OLLAMA_KEEP_ALIVE

    def normalized(self) -> "AppSettings":
        """Clamp and validate fields to safe ranges."""
        if self.output_mode not in ("typewriter", "paste"):
            self.output_mode = "typewriter"
        legacy_mode_map = {"messaging": "messages", "default": "notes"}
        self.context_override = legacy_mode_map.get(self.context_override, self.context_override)
        valid_modes = {m[0] for m in DICTATION_MODES}
        if self.context_override not in valid_modes:
            self.context_override = "auto"
        self.type_char_delay_seconds = max(0.0, min(float(self.type_char_delay_seconds), 0.25))
        self.min_recording_seconds = max(0.1, min(float(self.min_recording_seconds), 1.0))
        self.ollama_temperature = max(0.0, min(float(self.ollama_temperature), 1.0))
        self.whisper_language = (self.whisper_language or "auto").strip() or "auto"
        default_model = WHISPER_MODEL if sys.platform == "darwin" else FASTER_WHISPER_MODEL
        self.whisper_model = (self.whisper_model or default_model).strip() or default_model
        self.ollama_url = (self.ollama_url or OLLAMA_URL).strip() or OLLAMA_URL
        self.ollama_model = (self.ollama_model or OLLAMA_MODEL).strip() or OLLAMA_MODEL
        self.ollama_keep_alive = (self.ollama_keep_alive or OLLAMA_KEEP_ALIVE).strip() or OLLAMA_KEEP_ALIVE
        self.custom_vocabulary = [t.strip() for t in self.custom_vocabulary if t and t.strip()]
        try:
            resolve_hotkey(self.dictation_hotkey)
        except ValueError:
            self.dictation_hotkey = DICTATION_HOTKEY_NAME
        try:
            resolve_hotkey(self.edit_hotkey)
        except ValueError:
            self.edit_hotkey = EDIT_HOTKEY_NAME
        return self


def load_settings(path: Path = SETTINGS_FILE) -> AppSettings:
    """Load persisted AppSettings from JSON, returning defaults if absent or invalid."""
    if not path.exists():
        return AppSettings().normalized()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        defaults = asdict(AppSettings())
        merged = {key: raw.get(key, val) for key, val in defaults.items()}
        return AppSettings(**merged).normalized()
    except Exception:
        return AppSettings().normalized()


def save_settings(settings: AppSettings, path: Path = SETTINGS_FILE) -> None:
    """Persist AppSettings atomically to disk."""
    clean = settings.normalized()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(asdict(clean), indent=2), encoding="utf-8")
    tmp_path.replace(path)
