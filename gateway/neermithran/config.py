"""Static gateway configuration from environment variables.

Anything a farmer should be able to change (location, crops, tank sizes,
serial port) lives in the database and is edited from the dashboard instead.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader so we don't need python-dotenv."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Config:
    host: str
    port: int
    data_dir: Path
    dashboard_dir: Path
    weather_refresh_s: int
    control_interval_s: float

    @property
    def db_path(self) -> Path:
        return self.data_dir / "neermithran.db"


def load_config() -> Config:
    _load_dotenv(ROOT / ".env")
    return Config(
        host=os.getenv("NM_HOST", "0.0.0.0"),
        port=int(os.getenv("NM_PORT", "8000")),
        data_dir=Path(os.getenv("NM_DATA_DIR", ROOT / "data")),
        dashboard_dir=Path(os.getenv("NM_DASHBOARD_DIR", ROOT / "dashboard" / "dist")),
        weather_refresh_s=int(os.getenv("NM_WEATHER_REFRESH_S", "3600")),
        control_interval_s=float(os.getenv("NM_CONTROL_INTERVAL_S", "5")),
    )


# Defaults used the first time the database is created.
DEFAULT_LOCATION = {
    "name": "FX Engineering College, Tirunelveli",
    "latitude": 8.7139,
    "longitude": 77.7567,
}
DEFAULT_LINK = {"serial_port": "", "simulator": _bool(os.getenv("NM_SIMULATOR"), True)}
