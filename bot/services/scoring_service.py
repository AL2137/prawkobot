"""Punktacja egzaminu próbnego (FR-05, US-03). Czysta logika bez zależności od SDK."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional

from config import ExamConfig


@dataclass
class ExamAnswer:
    question_id: str
    given: Optional[str]
    time_ms: int
    timed_out: bool = False


@dataclass
class ExamResult:
    score: int
    max_score: int
    threshold: int
    correct_count: int
    total: int
    wrong_ids: List[str] = field(default_factory=list)
    timed_out_ids: List[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.score >= self.threshold

    @property
    def wrong_count(self) -> int:
        return len(self.wrong_ids)


def normalize_answer(raw: Optional[str]) -> Optional[str]:
    """Sprowadza odpowiedź użytkownika do klucza z bazy: TAK, NIE, A, B lub C."""
    if raw is None:
        return None
    text = str(raw).strip().upper().rstrip(".)!").strip()
    aliases = {"T": "TAK", "N": "NIE", "YES": "TAK", "NO": "NIE"}
    text = aliases.get(text, text)
    return text or None


def is_answer_correct(question: dict, given: Optional[str]) -> bool:
    return given is not None and normalize_answer(given) == question["correct"]


def time_limit_seconds(question: dict, config: ExamConfig) -> int:
    return config.for_type(question["type"]).time_limit_seconds


def is_within_time(question: dict, elapsed_ms: int, config: ExamConfig) -> bool:
    """Odpowiedź po czasie liczy się jako błędna (US-03). Margines time_grace_seconds
    kompensuje opóźnienie sieci między kliknięciem a dotarciem wiadomości do bota."""
    allowed_ms = (time_limit_seconds(question, config) + config.time_grace_seconds) * 1000
    return elapsed_ms <= allowed_ms


def score_exam(questions: Iterable[dict], answers: Dict[str, ExamAnswer], config: ExamConfig) -> ExamResult:
    """Liczy wynik. Pytanie bez odpowiedzi lub z odpowiedzią po czasie daje 0 pkt."""
    score = 0
    correct_count = 0
    total = 0
    wrong_ids: List[str] = []
    timed_out_ids: List[str] = []
    for question in questions:
        total += 1
        answer = answers.get(question["id"])
        if answer is not None and answer.timed_out:
            timed_out_ids.append(question["id"])
            wrong_ids.append(question["id"])
        elif answer is not None and is_answer_correct(question, answer.given):
            score += int(question["points"])
            correct_count += 1
        else:
            wrong_ids.append(question["id"])
    return ExamResult(
        score=score,
        max_score=config.max_score,
        threshold=config.pass_threshold,
        correct_count=correct_count,
        total=total,
        wrong_ids=wrong_ids,
        timed_out_ids=timed_out_ids,
    )
