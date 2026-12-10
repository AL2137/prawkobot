"""Zgłoszenia błędów w pytaniach od użytkowników.

Zgłoszenie zawiera pytanie, opis i tryb, ale nie identyfikator użytkownika (minimalizacja danych),
więc „wyczyść postępy” go nie usuwa i nie trzeba go wiązać z osobą. Limit zgłoszeń na godzinę
liczony jest w pamięci po pseudonimowym identyfikatorze i chroni bazę przed zalewem wpisów.
"""

from __future__ import annotations

import logging
import math
import uuid
from typing import Optional

from repositories.base import ReportRepository
from services import telemetry
from services.progress_service import utc_now_iso
from services.rate_limit import RateLimiter

logger = logging.getLogger(__name__)

MAX_REPORT_CHARS = 500


class ReportService:
    def __init__(self, repository: ReportRepository, limiter: Optional[RateLimiter] = None):
        self._repository = repository
        self._limiter = limiter

    def allowed(self, user_id: str) -> bool:
        """Zalicza próbę zgłoszenia do limitu użytkownika; False, gdy limit jest wyczerpany."""
        return self._limiter is None or self._limiter.hit(user_id)

    def retry_minutes(self, user_id: str) -> int:
        seconds = self._limiter.retry_after(user_id) if self._limiter else 0
        return max(1, math.ceil(seconds / 60))

    async def report(self, question: dict, text: str, mode: str) -> dict:
        report = {
            "id": f"r-{uuid.uuid4().hex}",
            "questionId": question["id"],
            "category": question["category"],
            "text": (text or "").strip()[:MAX_REPORT_CHARS],
            "mode": mode,
            "status": "new",
            "ts": utc_now_iso(),
        }
        await self._repository.add_report(report)
        logger.info("Zgłoszono błąd w pytaniu %s", question["id"])
        telemetry.track_event("QuestionReported", {"questionId": question["id"], "mode": mode})
        return report
