"""Zgłoszenia błędów w pytaniach: zapis bez danych użytkownika, limit na użytkownika."""

import asyncio

import pytest
from conftest import make_question

from repositories.cosmos_repo import CosmosContext
from repositories.memory_repo import InMemoryReportRepository
from services.rate_limit import RateLimiter
from services.report_service import MAX_REPORT_CHARS, ReportService


async def test_report_saved_without_user_and_trimmed():
    repo = InMemoryReportRepository()
    service = ReportService(repo, RateLimiter(5, 3600))
    question = make_question("Q-9", category="predkosc")
    saved = await service.report(question, "  zła odpowiedź  ", mode="review")
    assert saved["questionId"] == "Q-9" and saved["category"] == "predkosc"
    assert saved["text"] == "zła odpowiedź" and saved["mode"] == "review" and saved["status"] == "new"
    assert saved["id"].startswith("r-") and "userId" not in saved
    await service.report(question, "y" * (MAX_REPORT_CHARS + 50), mode="learn")
    assert [len(r["text"]) for r in await repo.list_reports()] == [len("zła odpowiedź"), MAX_REPORT_CHARS]


def test_report_limit_is_per_user():
    service = ReportService(InMemoryReportRepository(), RateLimiter(1, 3600))
    assert service.allowed("u-1")
    assert not service.allowed("u-1")
    assert service.allowed("u-2")
    assert service.retry_minutes("u-1") == 60


def test_report_without_limiter_is_always_allowed():
    service = ReportService(InMemoryReportRepository())
    assert all(service.allowed("u-1") for _ in range(100))


class FakeDatabase:
    def __init__(self, mode):
        self.mode = mode

    async def read(self):
        if self.mode == "fail":
            raise RuntimeError("Cosmos DB niedostępny (atrapa)")
        if self.mode == "slow":
            await asyncio.sleep(5)
        return {"id": "prawkobot"}


@pytest.mark.parametrize("mode, expected", [("ok", True), ("fail", False), ("slow", False)])
async def test_cosmos_health_check(mode, expected):
    context = CosmosContext("https://example.invalid:443/", key="klucz-testowy")
    context._database = FakeDatabase(mode)
    assert await context.check(timeout_seconds=0.2) is expected
