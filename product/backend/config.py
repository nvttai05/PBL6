from dataclasses import dataclass
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    database_path: Path = ROOT / "runtime/product/database/product.sqlite3"
    frontend_path: Path = ROOT / "product/frontend/dist"
    log_path: Path = ROOT / "runtime/product/logs/api.log"
    host: str = "127.0.0.1"
    port: int = 8001
    mode: str = "simulation"
    data_root: Path = ROOT / "data/product"
    backup_root: Path = ROOT / "runtime/product/backups"
    serial_port: str = ""
    serial_kind: str = "native-cdc"
    hardware_enabled: bool = False
    simulation_speed: float = 1.0
    baseline_s: int = 60
    wait_prepare_s: int = 30
    wait_stabilize_s: int = 60
    exposure_s: int = 120
    recovery_s: int = 60
    command_timeout_s: float = 8
    ai_adapter: str = "unconfigured"
    ai_timeout_s: float = 30
    ai_model_dir: Path = ROOT / 'models/rescnn64/20261119_053351_6b8717'
    ai_cpu_threads: int = 1
    session_hours: int = 8
    cookie_secure: bool = False
    allowed_origins: tuple[str, ...] = ("http://127.0.0.1:8001", "http://localhost:8001",
                                      "http://127.0.0.1:5173", "http://localhost:5173")

    def __post_init__(self):
        if self.mode not in ("simulation", "emulation", "hardware"):
            raise ValueError("Unknown mode")
        if self.mode == "hardware" and (not self.hardware_enabled or not self.serial_port or self.simulation_speed != 1):
            raise ValueError("Hardware requires hardware_enabled, verified serial_port and real-time clock")
        if self.serial_kind not in ("native-cdc", "uart") or not 1 <= self.simulation_speed <= 20:
            raise ValueError("Invalid transport or simulation speed")
        for value in (self.baseline_s, self.exposure_s, self.recovery_s):
            if type(value) is not int or not 1 <= value <= 3600:
                raise ValueError("Phase durations must be integers in [1,3600]")
        if any(type(v) is not int or not 1 <= v <= 3600 for v in (self.wait_prepare_s, self.wait_stabilize_s)):
            raise ValueError("Invalid WAIT duration")
        if self.ai_adapter not in ("unconfigured", "mock") and not self.ai_adapter.startswith("plugin:"):
            raise ValueError("AI adapter must be unconfigured, mock, or plugin:module:Class")
        if self.ai_adapter == "mock" and self.mode == "hardware":
            raise ValueError("Mock AI is restricted to simulation/emulation")
        if not .05 <= self.ai_timeout_s <= 300:
            raise ValueError('AI timeout must be in [.05,300] seconds')
        if type(self.ai_cpu_threads) is not int or not 1 <= self.ai_cpu_threads <= 8:
            raise ValueError('AI CPU threads must be in [1,8]')
        if not 1 <= self.port <= 65535 or not 1 <= self.session_hours <= 168:
            raise ValueError("Invalid port or session lifetime")

    @classmethod
    def load(cls):
        selected = os.environ.get("ROBONOSE_PRODUCT_CONFIG")
        local = ROOT / "configs/product.local.json"
        path = Path(selected) if selected else local if local.is_file() else ROOT / "configs/product.example.json"
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        for key in ("database_path", "frontend_path", "log_path", "data_root", "backup_root", "ai_model_dir"):
            if key in value:
                candidate = Path(value[key])
                value[key] = candidate if candidate.is_absolute() else ROOT / candidate
        if "allowed_origins" in value:
            value["allowed_origins"] = tuple(value["allowed_origins"])
        if os.environ.get("ROBONOSE_PRODUCT_SIMULATION") == "1":
            value["mode"] = "simulation"
        return cls(**value)
