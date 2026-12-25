"""Routing and authentication isolation for local and PC solvers."""
from dataclasses import replace

import pytest

from rag.config import load_settings
from rag.integrations.lumerical_tools import build_eda_client
from rag.solver_profiles import load_solver_profile, select_solver_target


def test_legacy_pc_connection_is_preserved(tmp_path):
    profile = load_solver_profile(
        {"EDA_SERVER_URL": "http://pc:8002", "EDA_API_TOKEN": "pc-secret"},
        tmp_path / "target",
    )
    assert (profile.target, profile.url, profile.token) == ("pc", "http://pc:8002", "pc-secret")


def test_switching_preserves_credentials_and_off_disables_connection(tmp_path):
    env = {"EDA_SERVER_URL": "http://pc:8002", "EDA_API_TOKEN": "pc-secret"}
    target_file = tmp_path / "target"
    select_solver_target("local", target_file)
    local = load_solver_profile(env, target_file)
    assert local.url == "http://127.0.0.1:8002" and local.token is None
    select_solver_target("off", target_file)
    off = load_solver_profile(env, target_file)
    assert off.url is None and off.token is None
    select_solver_target("pc", target_file)
    assert load_solver_profile(env, target_file).token == "pc-secret"


def test_process_override_and_separate_profile_credentials(tmp_path):
    target_file = tmp_path / "target"
    select_solver_target("off", target_file)
    env = {"EDA_SOLVER_TARGET": "local", "EDA_LOCAL_SERVER_URL": "http://localhost:8003",
           "EDA_LOCAL_API_TOKEN": "local-secret", "EDA_API_TOKEN": "pc-secret"}
    profile = load_solver_profile(env, target_file)
    assert (profile.url, profile.token) == ("http://localhost:8003", "local-secret")
    env.update(EDA_SOLVER_TARGET="pc", EDA_PC_SERVER_URL="http://other-pc:8004", EDA_PC_API_TOKEN="")
    profile = load_solver_profile(env, target_file)
    assert profile.url == "http://other-pc:8004" and profile.token is None


def test_invalid_target_fails_without_falling_back(tmp_path):
    with pytest.raises(ValueError):
        load_solver_profile({"EDA_SOLVER_TARGET": "typo"}, tmp_path / "target")
    with pytest.raises(ValueError):
        select_solver_target("typo", tmp_path / "target")


def test_disabled_settings_prevent_client_creation(monkeypatch):
    monkeypatch.setenv("EDA_SOLVER_TARGET", "off")
    settings = replace(load_settings(), eda_server_url="http://must-not-connect:8002")
    with pytest.raises(RuntimeError, match="Solver đang tắt"):
        build_eda_client(settings)


def test_settings_routes_existing_callers_to_local(monkeypatch):
    monkeypatch.setenv("EDA_SOLVER_TARGET", "local")
    monkeypatch.setenv("EDA_LOCAL_API_TOKEN", "")
    monkeypatch.setenv("EDA_LOCAL_SERVER_URL", "http://localhost:8003")
    monkeypatch.setenv("EDA_API_TOKEN", "pc-secret")
    settings = load_settings()
    assert settings.eda_target == "local"
    assert settings.eda_server_url == "http://localhost:8003"
    assert settings.eda_api_token is None
