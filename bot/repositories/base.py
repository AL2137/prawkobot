"""Interfejsy repozytoriów. Dialogi i serwisy zależą tylko od nich, więc lokalnie można użyć
implementacji w pamięci, a w Azure implementacji na Cosmos DB (ADR-03)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List, Optional


class QuestionRepository(ABC):
    @abstractmethod
    async def list_questions(self) -> List[dict]:
        """Wszystkie pytania (kontener questions, klucz partycji /category)."""

    @abstractmethod
    async def upsert_questions(self, questions: List[dict]) -> int:
        """Dodaje lub aktualizuje pytania (import FR-14). Zwraca liczbę zapisanych."""


class ProgressRepository(ABC):
    @abstractmethod
    async def add_attempts(self, attempts: List[dict]) -> None:
        """Zapisuje odpowiedzi (kind=answer) lub wyniki egzaminów (kind=exam) w kontenerze attempts."""

    @abstractmethod
    async def list_attempts(self, user_id: str, kind: Optional[str] = None) -> List[dict]:
        """Historia użytkownika, od najstarszych."""

    @abstractmethod
    async def get_user(self, user_id: str) -> Optional[dict]:
        """Profil użytkownika z kontenera users."""

    @abstractmethod
    async def upsert_user(self, user: dict) -> None:
        """Zapisuje profil użytkownika."""

    @abstractmethod
    async def delete_user_data(self, user_id: str) -> int:
        """Usuwa profil i całą historię użytkownika (FR-15, RODO). Zwraca liczbę usuniętych dokumentów."""


class ReportRepository(ABC):
    @abstractmethod
    async def add_report(self, report: dict) -> None:
        """Zapisuje zgłoszenie błędu w pytaniu (kontener reports, klucz partycji /questionId)."""

    @abstractmethod
    async def list_reports(self) -> List[dict]:
        """Wszystkie zgłoszenia, od najstarszych."""
