"""Configuration loader — reads from YAML with macOS Keychain integration for secrets."""

from __future__ import annotations

import subprocess
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_CONFIG = _PROJECT_ROOT / "configs" / "default.yaml"


class ChatWebConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8420


class ChatTerminalConfig(BaseModel):
    prompt_symbol: str = ">"
    show_timestamps: bool = True
    max_history: int = 100


class ChatConfig(BaseModel):
    mode: str = "web"
    web: ChatWebConfig = Field(default_factory=ChatWebConfig)
    terminal: ChatTerminalConfig = Field(default_factory=ChatTerminalConfig)
    focus_hotkey: str = "ctrl+opt+a"


class CaptureConfig(BaseModel):
    method: str = "screen"  # "screen" or "camera"
    camera_index: int = 0
    fps_idle: float = 1.0
    fps_active: float = 5.0
    fps_user_active: float = 0.2
    display: str = "main"


class OCRConfig(BaseModel):
    engine: str = "apple_vision"
    languages: list[str] = Field(default_factory=lambda: ["en"])


class ChangeDetectionConfig(BaseModel):
    threshold: float = 0.05


class EyesConfig(BaseModel):
    capture: CaptureConfig = Field(default_factory=CaptureConfig)
    ocr: OCRConfig = Field(default_factory=OCRConfig)
    change_detection: ChangeDetectionConfig = Field(default_factory=ChangeDetectionConfig)
    privacy_zones: list[dict] = Field(default_factory=list)


class LLMConfig(BaseModel):
    provider: str = "gemini"
    model: str = "gemini-2.5-pro"
    temperature: float = 0.2
    max_tokens: int = 4096
    project_id: str | None = None
    location: str = "us-central1"


class BrainConfig(BaseModel):
    llm: LLMConfig = Field(default_factory=LLMConfig)
    context_window_size: int = 20
    confirmation_required: list[str] = Field(
        default_factory=lambda: ["delete", "send", "close_unsaved", "shutdown", "install"]
    )


class HandsConfig(BaseModel):
    typing_speed_ms: int = 50
    max_actions_per_second: int = 20
    retry_count: int = 3
    retry_backoff_ms: int = 500
    coordinate_bounds: dict[str, int] = Field(default_factory=dict)
    relay_mode: str = "local"   # "local" uses CGEvent; "pico" routes mouse/keyboard through PicoRelay
    pico_port: str = ""         # Serial port, e.g. "/dev/tty.usbmodem14101". "" = auto-detect.
    pico_baud: int = 115200
    pointer_scale_x: float = 1.0
    pointer_scale_y: float = 1.0
    screen_switch_delay_ms: int = 3000


class MenuBarConfig(BaseModel):
    enabled: bool = True


class FeedbackConfig(BaseModel):
    menu_bar: MenuBarConfig = Field(default_factory=MenuBarConfig)
    inline_screenshots: bool = True
    progress_updates: bool = True


class ActionLogConfig(BaseModel):
    db_path: str = "~/.agent/actions.db"
    screenshot_before_after: bool = True
    retention_days: int = 30


class MemoryConfig(BaseModel):
    action_log: ActionLogConfig = Field(default_factory=ActionLogConfig)


class SafetyConfig(BaseModel):
    kill_switch_hotkey: str = "cmd+shift+escape"
    physical_input_timeout_ms: int = 3000
    daily_api_cost_cap_usd: float = 5.0


class TelegramConfig(BaseModel):
    enabled: bool = False
    operator_chat_id: int = 0
    poll_interval_s: float = 1.0
    alert_cooldown_s: float = 30.0


class AgentConfig(BaseModel):
    name: str = "Desktop Agent"
    version: str = "0.1.0"
    chat: ChatConfig = Field(default_factory=ChatConfig)
    eyes: EyesConfig = Field(default_factory=EyesConfig)
    brain: BrainConfig = Field(default_factory=BrainConfig)
    hands: HandsConfig = Field(default_factory=HandsConfig)
    feedback: FeedbackConfig = Field(default_factory=FeedbackConfig)
    memory: MemoryConfig = Field(default_factory=MemoryConfig)
    safety: SafetyConfig = Field(default_factory=SafetyConfig)
    telegram: TelegramConfig = Field(default_factory=TelegramConfig)


def load_config(path: Path | None = None) -> AgentConfig:
    """Load configuration from a YAML file."""
    config_path = path or _DEFAULT_CONFIG
    if config_path.exists():
        with open(config_path) as f:
            data = yaml.safe_load(f) or {}
        # The YAML has a top-level "agent" key wrapping everything
        if "agent" in data:
            data = data["agent"]
        return AgentConfig.model_validate(data)
    return AgentConfig()


def get_telegram_token() -> str | None:
    """Retrieve the Telegram bot token from macOS Keychain."""
    return get_api_key(account="telegram-bot-token")


def get_api_key(service: str = "computer-control-agent", account: str = "gemini-api-key") -> str | None:
    """Retrieve an API key from macOS Keychain."""
    try:
        result = subprocess.run(
            ["security", "find-generic-password", "-s", service, "-a", account, "-w"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass
    return None


@lru_cache
def get_config() -> AgentConfig:
    """Get the singleton configuration instance."""
    return load_config()
