from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    cactus_model: str = "Qwen/Qwen3-0.6B"
    cactus_weights_dir: Path = Path("./cactus/weights")
    cactus_python_dir: Path = Path("./cactus/python")
    mobile_use_target: Literal["ios-sim", "android-usb", "android-emu"] = "ios-sim"
    mobile_use_simulator_name: str = "iPhone 17 Pro"
    mobile_use_android_serial: str = ""
    shim_host: str = "127.0.0.1"
    shim_port: int = 8787
    log_level: str = "INFO"


def load() -> Settings:
    return Settings()  # type: ignore[call-arg]
