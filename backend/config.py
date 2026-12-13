"""One central source for local serial, timeout, data, and alias settings."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> dict[str, str]:
    path = ROOT / ".env"
    values: dict[str, str] = {}
    if not path.exists(): return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line: continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


@dataclass(frozen=True)
class AppConfig:
    serial_port: str | None
    baud_rate: int
    heartbeat_ms: int
    data_dir: Path
    field_aliases: dict[str, list[str]]


def load_config() -> AppConfig:
    dotenv = _load_dotenv()
    def get(key: str, fallback: str = "") -> str:
        return os.getenv(key, dotenv.get(key, fallback)).strip()
    baud = int(get("P15_BAUD_RATE", "9600"))
    heartbeat = int(get("P15_HEARTBEAT_MS", "3000"))
    if baud not in {9600, 115200}: raise ValueError("P15_BAUD_RATE must be 9600 or 115200")
    if heartbeat < 250: raise ValueError("P15_HEARTBEAT_MS must be at least 250")
    raw_aliases = get("P15_FIELD_ALIASES", "{}")
    aliases = json.loads(raw_aliases)
    if not isinstance(aliases, dict) or any(not isinstance(v, list) or not all(isinstance(x, str) for x in v) for v in aliases.values()):
        raise ValueError("P15_FIELD_ALIASES must be a JSON object of string arrays")
    configured_data_dir = get("P15_DATA_DIR")
    data_dir = Path(configured_data_dir or ROOT / "data")
    if not data_dir.is_absolute(): data_dir = ROOT / data_dir
    return AppConfig(get("P15_SERIAL_PORT") or None, baud, heartbeat, data_dir, aliases)
