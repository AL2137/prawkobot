"""Konfiguracja egzaminu w pliku (R-06) i zmiennych środowiskowych (NFR-05)."""

import pytest

from config import DefaultConfig, ExamConfig


def test_exam_config_matches_official_rules(exam_config):
    assert exam_config.total_questions == 32
    assert exam_config.basic.count == 20 and exam_config.specialist.count == 12
    assert exam_config.max_score == 74
    assert exam_config.pass_threshold == 68


def test_exam_config_rejects_inconsistent_distribution():
    data = {
        "basic": {"count": 20, "points_distribution": {"3": 10, "2": 6, "1": 3}, "answer_seconds": 15},
        "specialist": {"count": 12, "points_distribution": {"3": 6, "2": 4, "1": 2}, "answer_seconds": 50},
        "pass_threshold": 68,
    }
    with pytest.raises(ValueError):
        ExamConfig.from_dict(data)


def test_exam_rules_change_without_code():
    data = {
        "basic": {"count": 2, "points_distribution": {"3": 2}, "answer_seconds": 10},
        "specialist": {"count": 1, "points_distribution": {"1": 1}, "answer_seconds": 30},
        "pass_threshold": 5,
    }
    cfg = ExamConfig.from_dict(data)
    assert (cfg.total_questions, cfg.max_score, cfg.pass_threshold) == (3, 7, 5)


def test_local_mode_without_azure_settings():
    cfg = DefaultConfig()
    assert not cfg.use_cosmos and not cfg.use_openai
    # Bez MicrosoftAppId uwierzytelnianie jest wyłączone (Emulator), więc typ musi być MultiTenant.
    assert cfg.APP_TYPE == "MultiTenant"


def test_azure_bot_identity_is_kept(monkeypatch):
    cfg = DefaultConfig(APP_ID="11111111-1111-1111-1111-111111111111", APP_TYPE="UserAssignedMSI")
    assert cfg.APP_TYPE == "UserAssignedMSI"


def test_daily_goal_from_config_file_with_default(exam_config):
    assert exam_config.daily_goal == 20
    data = {
        "basic": {"count": 1, "points_distribution": {"3": 1}, "answer_seconds": 10},
        "specialist": {"count": 1, "points_distribution": {"1": 1}, "answer_seconds": 30},
        "pass_threshold": 1,
    }
    assert ExamConfig.from_dict(data).daily_goal == 20
    assert ExamConfig.from_dict({**data, "daily_goal": 5}).daily_goal == 5
