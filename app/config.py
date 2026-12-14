"""Configuración leída desde variables de entorno o .env."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Automatización de Soporte TI"
    database_url: str = "sqlite:///./data/tickets.db"

    # Clave compartida con Make (cabecera X-API-Key en el módulo HTTP)
    api_key: str = "cambia-esta-clave"

    ticket_prefix: str = "TI"
    timezone: str = "America/Guayaquil"


@lru_cache
def get_settings() -> Settings:
    return Settings()
