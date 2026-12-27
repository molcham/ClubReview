import os
from dataclasses import dataclass

from club import config
from club.services import evidence


@dataclass(frozen=True)
class UISettings:
    destination: str
    read_only: bool
    ai_mode: str
    ai_provider: evidence.AIProvider | None
    ai_ready: bool
    ai_error: str


def load_ui_settings():
    read_only = os.getenv("READ_ONLY", "0") == "1"
    mode = os.getenv("AI_MODE", "off")
    provider = evidence.ai_provider()
    ready = False
    error = ""
    if not read_only and mode != "off":
        try:
            evidence.ai_settings(mode, provider)
        except evidence.AIAnalysisError as exc:
            error = str(exc)
        else:
            ready = True
    return UISettings(
        destination="Google Sheets" if config.SINK == "google" else "로컬 Excel",
        read_only=read_only,
        ai_mode=mode,
        ai_provider=provider,
        ai_ready=ready,
        ai_error=error,
    )
