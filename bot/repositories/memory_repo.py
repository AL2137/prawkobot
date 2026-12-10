"""Repozytoria w pamięci do uruchomienia lokalnego (Bot Framework Emulator) i testów.
Pytania są czytane z pliku JSON, postępy giną po restarcie aplikacji."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Dict, List, Optional

from repositories.base import ProgressRepository, QuestionRepository, ReportRepository


class JsonQuestionRepository(QuestionRepository):
    def __init__(self, path: Path):
        self._path = Path(path)
        self._questions: Optional[Dict[str, dict]] = None

    def _load(self) -> Dict[str, dict]:
        if self._questions is None:
            with open(self._path, encoding="utf-8") as file:
                data = json.load(file)
            self._questions = {q["id"]: q for q in data}
        return self._questions

    async def list_questions(self) -> List[dict]:
        return [copy.deepcopy(q) for q in self._load().values()]

    async def upsert_questions(self, questions: List[dict]) -> int:
        store = self._load()
        for question in questions:
            store[question["id"]] = copy.deepcopy(question)
        return len(questions)


class InMemoryProgressRepository(ProgressRepository):
    def __init__(self):
        self._attempts: Dict[str, List[dict]] = {}
        self._users: Dict[str, dict] = {}

    async def add_attempts(self, attempts: List[dict]) -> None:
        for attempt in attempts:
            self._attempts.setdefault(attempt["userId"], []).append(copy.deepcopy(attempt))

    async def list_attempts(self, user_id: str, kind: Optional[str] = None) -> List[dict]:
        items = self._attempts.get(user_id, [])
        return [copy.deepcopy(a) for a in items if kind is None or a.get("kind") == kind]

    async def get_user(self, user_id: str) -> Optional[dict]:
        user = self._users.get(user_id)
        return copy.deepcopy(user) if user else None

    async def upsert_user(self, user: dict) -> None:
        self._users[user["userId"]] = copy.deepcopy(user)

    async def delete_user_data(self, user_id: str) -> int:
        removed = len(self._attempts.pop(user_id, []))
        if self._users.pop(user_id, None) is not None:
            removed += 1
        return removed


class InMemoryReportRepository(ReportRepository):
    def __init__(self):
        self._reports: List[dict] = []

    async def add_report(self, report: dict) -> None:
        self._reports.append(copy.deepcopy(report))

    async def list_reports(self) -> List[dict]:
        return [copy.deepcopy(r) for r in self._reports]
