from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки бота, читаются из переменных окружения и файла .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    tg_token: SecretStr
    openrouter_api_key: SecretStr
    model: str = "openai/gpt-4o-mini"
    owner_id: int
    max_history: int = 20
    db_path: str = "data/history.db"
    system_prompt: str = ""
    system_prompt_file: str = ""
    free_model: str = "openrouter/free"  # дефолт для всех, кроме владельца
    vision_model: str = "google/gemma-4-31b-it:free"  # модель для распознавания текста с фото
