"""Konfiguracja aplikacji PrawkoBot.

Wartości pochodzą ze zmiennych środowiskowych (lokalnie z pliku .env, w Azure z ustawień
App Service, gdzie sekrety są referencjami do Key Vault: NFR-05). Parametry egzaminu są
w pliku exam_config.json (wymaganie R-06: zmiana zasad bez zmiany kodu).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv jest opcjonalny w Azure
    pass

BASE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class QuestionTypeConfig:
    """Reguły dla jednego typu pytań (podstawowe TAK/NIE lub specjalistyczne A/B/C)."""

    count: int
    points_distribution: Dict[int, int]
    read_seconds: int
    answer_seconds: int

    @property
    def time_limit_seconds(self) -> int:
        return self.read_seconds + self.answer_seconds


@dataclass(frozen=True)
class ExamConfig:
    basic: QuestionTypeConfig
    specialist: QuestionTypeConfig
    pass_threshold: int
    time_grace_seconds: int = 3
    learn_batch_size: int = 10
    review_batch_size: int = 10
    daily_goal: int = 20

    @property
    def total_questions(self) -> int:
        return self.basic.count + self.specialist.count

    @property
    def max_score(self) -> int:
        return sum(
            points * count
            for type_cfg in (self.basic, self.specialist)
            for points, count in type_cfg.points_distribution.items()
        )

    def for_type(self, question_type: str) -> QuestionTypeConfig:
        return self.basic if question_type == "basic" else self.specialist

    @staticmethod
    def from_dict(data: dict) -> "ExamConfig":
        def type_cfg(raw: dict) -> QuestionTypeConfig:
            distribution = {int(k): int(v) for k, v in raw["points_distribution"].items()}
            if sum(distribution.values()) != raw["count"]:
                raise ValueError("Suma points_distribution musi być równa count w exam_config.json")
            return QuestionTypeConfig(
                count=int(raw["count"]),
                points_distribution=distribution,
                read_seconds=int(raw.get("read_seconds", 0)),
                answer_seconds=int(raw["answer_seconds"]),
            )

        return ExamConfig(
            basic=type_cfg(data["basic"]),
            specialist=type_cfg(data["specialist"]),
            pass_threshold=int(data["pass_threshold"]),
            time_grace_seconds=int(data.get("time_grace_seconds", 3)),
            learn_batch_size=int(data.get("learn_batch_size", 10)),
            review_batch_size=int(data.get("review_batch_size", 10)),
            daily_goal=int(data.get("daily_goal", 20)),
        )

    @staticmethod
    def load(path: Path) -> "ExamConfig":
        with open(path, encoding="utf-8") as file:
            return ExamConfig.from_dict(json.load(file))


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass
class DefaultConfig:
    """Nazwy APP_ID, APP_PASSWORD, APP_TYPE i APP_TENANTID są wymagane przez
    ConfigurationBotFrameworkAuthentication (weryfikacja tokenu JWT od Bot Connector: NFR-06)."""

    PORT: int = int(_env("PORT", "3978"))
    APP_ID: str = _env("MicrosoftAppId")
    APP_PASSWORD: str = _env("MicrosoftAppPassword")
    APP_TYPE: str = _env("MicrosoftAppType", "SingleTenant")
    APP_TENANTID: str = _env("MicrosoftAppTenantId")

    COSMOS_ENDPOINT: str = _env("COSMOS_ENDPOINT")
    COSMOS_KEY: str = _env("COSMOS_KEY")
    COSMOS_DATABASE: str = _env("COSMOS_DATABASE", "prawkobot")
    COSMOS_BOTSTATE_CONTAINER: str = _env("COSMOS_BOTSTATE_CONTAINER", "botstate")

    AZURE_OPENAI_ENDPOINT: str = _env("AZURE_OPENAI_ENDPOINT")
    AZURE_OPENAI_API_KEY: str = _env("AZURE_OPENAI_API_KEY")
    AZURE_OPENAI_DEPLOYMENT: str = _env("AZURE_OPENAI_DEPLOYMENT", "gpt-4.1-mini")
    AZURE_OPENAI_API_VERSION: str = _env("AZURE_OPENAI_API_VERSION", "2024-10-21")
    AI_TIMEOUT_SECONDS: float = float(_env("AI_TIMEOUT_SECONDS", "8"))
    AI_TEMPERATURE: float = float(_env("AI_TEMPERATURE", "0.2"))
    AI_MAX_INPUT_CHARS: int = int(_env("AI_MAX_INPUT_CHARS", "500"))

    # Limity żądań na godzinę (Z-2); 0 wyłącza limit. Liczone w pamięci jednej instancji.
    EXPERT_LIMIT_PER_HOUR: int = int(_env("EXPERT_LIMIT_PER_HOUR", "20"))
    AI_CALLS_PER_HOUR: int = int(_env("AI_CALLS_PER_HOUR", "300"))
    TOKEN_LIMIT_PER_HOUR: int = int(_env("TOKEN_LIMIT_PER_HOUR", "30"))
    REPORT_LIMIT_PER_HOUR: int = int(_env("REPORT_LIMIT_PER_HOUR", "10"))
    # Ile sekund /health czeka na odpowiedź Cosmos DB, zanim zgłosi błąd.
    HEALTH_TIMEOUT_SECONDS: float = float(_env("HEALTH_TIMEOUT_SECONDS", "5"))

    DIRECT_LINE_SECRET: str = _env("DIRECT_LINE_SECRET")
    DIRECT_LINE_ENDPOINT: str = _env("DIRECT_LINE_ENDPOINT", "https://europe.directline.botframework.com")

    APPLICATIONINSIGHTS_CONNECTION_STRING: str = _env("APPLICATIONINSIGHTS_CONNECTION_STRING")
    USER_ID_SALT: str = _env("USER_ID_SALT", "prawkobot-local")

    QUESTIONS_FILE: Path = Path(_env("QUESTIONS_FILE", str(BASE_DIR / "data" / "questions.json")))
    EXAM: ExamConfig = field(
        default_factory=lambda: ExamConfig.load(Path(_env("EXAM_CONFIG_FILE", str(BASE_DIR / "exam_config.json"))))
    )

    def __post_init__(self):
        # Bez MicrosoftAppId (lokalnie w Emulatorze) uwierzytelnianie jest wyłączone, a SDK
        # akceptuje wtedy tylko typ MultiTenant. W Azure obowiązuje SingleTenant lub
        # UserAssignedMSI z identyfikatorem aplikacji i tenantem (ADR-05).
        if not self.APP_ID:
            self.APP_TYPE = "MultiTenant"

    @property
    def use_cosmos(self) -> bool:
        return bool(self.COSMOS_ENDPOINT)

    @property
    def use_openai(self) -> bool:
        return bool(self.AZURE_OPENAI_ENDPOINT)
