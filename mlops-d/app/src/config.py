from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore"
    )

    database_url: str

    qdrant_url: str = "http://qdrant:6333"

    domain_api_url: str = "http://building-api:8001"
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"
    deepseek_timeout: float = 60.0
    
    deepseek_api_key: str = ""
    user_tokens_json: str = ""

    app_name: str = "Building Assistant"

    environment: str = "development"


settings = Settings()
