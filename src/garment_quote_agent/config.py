from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env"
_values = dotenv_values(ENV_FILE)


def _value(name: str, default: str = "") -> str:
    return os.getenv(name, _values.get(name) or default).strip()


@dataclass(frozen=True)
class Settings:
    ark_api_key: str = _value("ARK_API_KEY")
    ark_base_url: str = _value("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/plan/v3")
    ark_model: str = _value("ARK_MODEL", "deepseek-v4.1-flash-1214")
    embedding_base_url: str = _value("EMBEDDING_BASE_URL", "http://127.0.0.1:11434")
    embedding_model: str = _value("EMBEDDING_MODEL", "qwen3-embedding:0.6b")
    database_path: Path = Path(_value("INSPECTION_DATABASE_PATH", str(ROOT / "data/runtime/inspection.db")))
    evidence_dir: Path = Path(_value("INSPECTION_EVIDENCE_DIR", str(ROOT / "data/runtime/evidence")))


settings = Settings()
