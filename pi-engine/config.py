from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WOOLY_PI_", env_file=".env", extra="ignore")

    cactus_python_dir: Path = Path("/opt/wooly/cactus/python")
    cactus_model: str = "Qwen/Qwen3-0.6B"
    whisper_model: str = "openai/whisper-tiny"

    host: str = "0.0.0.0"
    port: int = 9100
    shared_key: str = "changeme"

    max_tokens: int = 256
    temperature: float = 0.2

    log_level: str = "info"


def load() -> Settings:
    return Settings()
