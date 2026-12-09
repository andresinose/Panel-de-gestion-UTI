"""Configuración central (lee .env). Ningún valor del servidor se escribe en código."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    llm_url: str = os.getenv("LLM_URL", "http://localhost:8000/v1")
    llm_model: str = os.getenv("LLM_MODEL", "Qwen/Qwen3-8B-AWQ")
    llm_api_key: str = os.getenv("LLM_API_KEY", "EMPTY")
    max_context: int = int(os.getenv("MAX_CONTEXT", "8132"))
    max_concurrent: int = int(os.getenv("MAX_CONCURRENT", "4"))  # turnos simultáneos hacia el servidor Qwen
    max_message_chars: int = int(os.getenv("MAX_MESSAGE_CHARS", "4000"))
    inbox_dir: Path = ROOT / "data" / "inbox"
    store_dir: Path = Path(os.getenv("STORE_DIR") or ROOT / "data" / "store")
    docs_dir: Path = ROOT / "docs"
    outputs_dir: Path = ROOT / "data" / "outputs"


settings = Settings()
