from app.core.config import Settings


def test_database_url_is_async_dsn() -> None:
    s = Settings(database_url_override=None, postgres_user="u", postgres_password="p",
                 postgres_host="h", postgres_port=5432, postgres_db="db")
    assert s.database_url.startswith("postgresql+asyncpg://")
    assert "h:5432" in s.database_url


def test_database_url_override_wins() -> None:
    s = Settings(database_url_override="sqlite+aiosqlite:///./x.db")
    assert s.database_url == "sqlite+aiosqlite:///./x.db"


def test_cors_origins_parsed_to_list() -> None:
    s = Settings(cors_origins="http://a.com, http://b.com ,")
    assert s.cors_origins_list == ["http://a.com", "http://b.com"]


def test_is_production_flag() -> None:
    assert Settings(app_env="production").is_production is True
    assert Settings(app_env="development").is_production is False


def test_enabled_subjects_defaults_to_biology() -> None:
    assert Settings().enabled_subjects_list == ["biology"]


def test_enabled_subjects_parsed_and_lowercased() -> None:
    s = Settings(enabled_subjects="Biology, Physics ,")
    assert s.enabled_subjects_list == ["biology", "physics"]
