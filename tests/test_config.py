from __future__ import annotations

from scripts import config


def test_db_path_honors_housing_db_path(monkeypatch, tmp_path):
    custom = tmp_path / "custom.db"
    monkeypatch.setenv("HOUSING_DB_PATH", str(custom))
    assert config.db_path() == custom


def test_db_path_defaults_to_data_listings_db(monkeypatch):
    monkeypatch.delenv("HOUSING_DB_PATH", raising=False)
    monkeypatch.delenv("HOUSING_DATA_DIR", raising=False)
    assert config.db_path() == config.project_root() / "data" / "listings.db"


def test_data_dir_defaults_to_data(monkeypatch):
    monkeypatch.delenv("HOUSING_DATA_DIR", raising=False)
    assert config.data_dir() == config.project_root() / "data"


def test_profiles_dir_defaults_to_public_profiles(monkeypatch):
    monkeypatch.delenv("HOUSING_PROFILES_DIR", raising=False)
    monkeypatch.delenv("HOUSING_DATA_DIR", raising=False)
    assert config.profiles_dir() == config.project_root() / "profiles"


def test_subscriber_profiles_path_defaults(monkeypatch):
    monkeypatch.delenv("HOUSING_DATA_DIR", raising=False)
    expected = config.project_root() / "data" / "subscriber_profiles.json"
    assert config.subscriber_profiles_path() == expected


def test_contact_endpoint_id_reads_env(monkeypatch):
    monkeypatch.setenv("CONTACT_ENDPOINT_ID", "demo-endpoint")
    assert config.contact_endpoint_id() == "demo-endpoint"
