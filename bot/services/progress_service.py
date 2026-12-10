"""Historia odpowiedzi, statystyki (FR-07, FR-08), powtórki metodą Leitnera (FR-09),
cel dzienny i seria dni nauki."""

from __future__ import annotations

import hashlib
import logging
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Callable, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from repositories.base import ProgressRepository
from services.scoring_service import ExamAnswer, ExamResult

logger = logging.getLogger(__name__)

# Dzień nauki liczy się według czasu polskiego (północ w Polsce, nie UTC).
DEFAULT_TIMEZONE = "Europe/Warsaw"

# Powtórki metodą Leitnera: po ilu dniach pytanie z danego pudełka wraca do powtórki.
# Błąd przenosi pytanie do pudełka 1 (powtórka od razu), poprawna odpowiedź w terminie o jedno
# pudełko wyżej, a poprawna odpowiedź w ostatnim pudełku kończy powtórki tego pytania.
LEITNER_INTERVALS_DAYS = {1: 0, 2: 1, 3: 3, 4: 7, 5: 14}
LEITNER_LAST_BOX = max(LEITNER_INTERVALS_DAYS)


def utc_now_iso(now: Optional[datetime] = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def pseudonymize(channel_id: str, channel_user_id: str, salt: str) -> str:
    """Pseudonimowy identyfikator: skrót SHA-256 z kanału i identyfikatora z kanału (NFR-08)."""
    digest = hashlib.sha256(f"{salt}|{channel_id}|{channel_user_id}".encode("utf-8")).hexdigest()
    return f"u-{digest[:32]}"


@dataclass
class CategoryStats:
    category: str
    answers: int = 0
    correct: int = 0

    @property
    def pct(self) -> int:
        return round(100 * self.correct / self.answers) if self.answers else 0


@dataclass
class ProgressStats:
    answers: int = 0
    correct: int = 0
    distinct_questions: int = 0
    categories: Dict[str, CategoryStats] = field(default_factory=dict)
    exam_count: int = 0
    exams_passed: int = 0
    best_exam: Optional[int] = None
    last_exam: Optional[int] = None
    recent_exams_passed: bool = False

    @property
    def pct(self) -> int:
        return round(100 * self.correct / self.answers) if self.answers else 0

    @property
    def weakest_category(self) -> Optional[str]:
        """Dział z najniższym odsetkiem poprawnych (min. 3 odpowiedzi, żeby uniknąć przypadku)."""
        candidates = [c for c in self.categories.values() if c.answers >= 3]
        if not candidates:
            return None
        weakest = min(candidates, key=lambda c: (c.pct, -c.answers))
        return weakest.category if weakest.pct < 100 else None


@dataclass(frozen=True)
class DailyProgress:
    """Postęp dnia: odpowiedzi dziś, cel dzienny i seria kolejnych dni z co najmniej jedną odpowiedzią."""

    answers_today: int
    goal: int
    streak: int
    goal_just_reached: bool = False

    @property
    def goal_met(self) -> bool:
        return self.goal > 0 and self.answers_today >= self.goal


def _load_timezone(name: str) -> tzinfo:
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        # Windows bez pakietu tzdata: lepiej liczyć dni w UTC niż nie działać.
        logger.warning("Brak strefy czasowej %s (zainstaluj tzdata), dni nauki liczę w UTC", name)
        return timezone.utc


def compute_stats(attempts: List[dict], recent_exams: int = 3) -> ProgressStats:
    stats = ProgressStats()
    seen = set()
    exams = []
    for attempt in attempts:
        if attempt.get("kind") == "exam":
            exams.append(attempt)
            continue
        if attempt.get("kind") != "answer":
            continue
        stats.answers += 1
        seen.add(attempt["questionId"])
        category = stats.categories.setdefault(attempt["category"], CategoryStats(category=attempt["category"]))
        category.answers += 1
        if attempt.get("correct"):
            stats.correct += 1
            category.correct += 1
    stats.distinct_questions = len(seen)
    exams.sort(key=lambda e: e.get("ts", ""))
    stats.exam_count = len(exams)
    stats.exams_passed = sum(1 for e in exams if e.get("passed"))
    if exams:
        stats.best_exam = max(int(e["score"]) for e in exams)
        stats.last_exam = int(exams[-1]["score"])
        last = exams[-recent_exams:]
        stats.recent_exams_passed = len(last) >= recent_exams and all(e.get("passed") for e in last)
    return stats


@dataclass(frozen=True)
class ReviewPlan:
    """Pytania, które dziś przypada powtórzyć, i najbliższy termin kolejnej powtórki (None: brak)."""

    question_ids: List[str]
    next_due: Optional[date] = None


def _local_day(ts: str, tz: tzinfo) -> date:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(tz).date()


def _leitner_box(items: List[dict], tz: tzinfo) -> Tuple[int, Optional[date]]:
    """Pudełko pytania po całej historii odpowiedzi i termin powtórki (0: pytanie poza powtórkami)."""
    box, due = 0, None
    for attempt in items:
        day = _local_day(attempt["ts"], tz)
        if not attempt.get("correct"):
            box = 1
        elif box and day >= due:  # poprawna odpowiedź przed terminem nie przyspiesza awansu
            box = box + 1 if box < LEITNER_LAST_BOX else 0
        else:
            continue
        due = day + timedelta(days=LEITNER_INTERVALS_DAYS[box]) if box else None
    return box, due


def select_due_questions(attempts: List[dict], today: date, tz: tzinfo, limit: int = 10) -> ReviewPlan:
    """Powtórki rozłożone w czasie (system Leitnera) liczone z historii odpowiedzi, bez osobnych
    danych w bazie. Do powtórek trafia każde pytanie z błędną odpowiedzią; najpierw idą pytania
    z niższych pudełek (świeższe błędy), a w pudełku te najdłużej czekające."""
    history: Dict[str, List[dict]] = defaultdict(list)
    for attempt in attempts:
        if attempt.get("kind") == "answer" and attempt.get("ts"):
            history[attempt["questionId"]].append(attempt)
    due_now, later = [], []
    for question_id, items in history.items():
        items.sort(key=lambda a: a["ts"])
        box, due = _leitner_box(items, tz)
        if not box:
            continue
        if due <= today:
            due_now.append((box, due, items[-1]["ts"], question_id))
        else:
            later.append(due)
    due_now.sort()
    return ReviewPlan([question_id for *_, question_id in due_now[:limit]], min(later) if later else None)


class ProgressService:
    def __init__(
        self,
        repository: ProgressRepository,
        daily_goal: int = 20,
        timezone_name: str = DEFAULT_TIMEZONE,
        clock: Optional[Callable[[], datetime]] = None,
    ):
        self._repository = repository
        self._daily_goal = daily_goal
        self._tz = _load_timezone(timezone_name)
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def _today(self) -> date:
        return self._clock().astimezone(self._tz).date()

    def _now_iso(self) -> str:
        return utc_now_iso(self._clock())

    @staticmethod
    def answer_attempt(
        user_id: str,
        question: dict,
        given: Optional[str],
        correct: bool,
        time_ms: int,
        mode: str,
        ts: Optional[str] = None,
    ) -> dict:
        return {
            "id": f"a-{uuid.uuid4().hex}",
            "userId": user_id,
            "kind": "answer",
            "questionId": question["id"],
            "category": question["category"],
            "given": given,
            "correct": bool(correct),
            "timeMs": int(time_ms),
            "mode": mode,
            "ts": ts or utc_now_iso(),
        }

    async def record_answer(
        self, user_id: str, question: dict, given: Optional[str], correct: bool, time_ms: int, mode: str
    ) -> DailyProgress:
        attempt = self.answer_attempt(user_id, question, given, correct, time_ms, mode, self._now_iso())
        await self._repository.add_attempts([attempt])
        return await self._touch_user(user_id, answers=1)

    async def record_exam(
        self,
        user_id: str,
        questions: List[dict],
        answers: Dict[str, ExamAnswer],
        result: ExamResult,
    ) -> DailyProgress:
        """Zapisuje wszystkie odpowiedzi z egzaminu i jego wynik. Wywoływane dopiero po
        ukończeniu egzaminu, więc przerwany egzamin nie zostawia wyniku (UC2, scenariusz 4b)."""
        documents = []
        for question in questions:
            answer = answers.get(question["id"])
            correct = question["id"] not in result.wrong_ids
            documents.append(
                self.answer_attempt(
                    user_id,
                    question,
                    answer.given if answer else None,
                    correct,
                    answer.time_ms if answer else 0,
                    "exam",
                    self._now_iso(),
                )
            )
        exam = {
            "id": f"e-{uuid.uuid4().hex}",
            "userId": user_id,
            "kind": "exam",
            "score": result.score,
            "max": result.max_score,
            "passed": result.passed,
            "wrongIds": result.wrong_ids,
            "timedOutIds": result.timed_out_ids,
            "ts": self._now_iso(),
        }
        documents.append(exam)
        await self._repository.add_attempts(documents)
        return await self._touch_user(user_id, answers=len(questions), exams=1)

    async def stats(self, user_id: str) -> ProgressStats:
        return compute_stats(await self._repository.list_attempts(user_id))

    async def review_plan(self, user_id: str, limit: int = 10) -> ReviewPlan:
        attempts = await self._repository.list_attempts(user_id, "answer")
        return select_due_questions(attempts, self._today(), self._tz, limit)

    def today(self) -> date:
        return self._today()

    async def daily(self, user_id: str) -> DailyProgress:
        """Cel dzienny i seria do karty postępów. Seria trwa, jeśli ostatnia nauka była dziś albo wczoraj."""
        user = await self._repository.get_user(user_id) or {}
        today = self._today()
        last_day = user.get("dayDate")
        streak = int(user.get("streak", 0))
        if last_day == today.isoformat():
            return DailyProgress(int(user.get("dayAnswers", 0)), self._daily_goal, streak)
        if last_day == (today - timedelta(days=1)).isoformat():
            return DailyProgress(0, self._daily_goal, streak)
        return DailyProgress(0, self._daily_goal, 0)

    async def reset(self, user_id: str) -> int:
        return await self._repository.delete_user_data(user_id)

    async def _touch_user(self, user_id: str, answers: int = 0, exams: int = 0) -> DailyProgress:
        now = self._now_iso()
        user = await self._repository.get_user(user_id) or {
            "userId": user_id,
            "createdAt": now,
            "totalAnswers": 0,
            "totalExams": 0,
        }
        user["totalAnswers"] = int(user.get("totalAnswers", 0)) + answers
        user["totalExams"] = int(user.get("totalExams", 0)) + exams
        user["lastActiveAt"] = now
        daily = self._advance_day(user, answers)
        await self._repository.upsert_user(user)
        return daily

    def _advance_day(self, user: dict, answers: int) -> DailyProgress:
        """Aktualizuje w profilu licznik dzisiejszych odpowiedzi i serię dni (bez dodatkowych zapytań do bazy)."""
        today = self._today().isoformat()
        last_day = user.get("dayDate")
        before = int(user.get("dayAnswers", 0)) if last_day == today else 0
        if last_day != today:
            yesterday = (self._today() - timedelta(days=1)).isoformat()
            user["streak"] = int(user.get("streak", 0)) + 1 if last_day == yesterday else 1
            user["dayDate"] = today
        after = before + answers
        user["dayAnswers"] = after
        goal = self._daily_goal
        return DailyProgress(after, goal, int(user["streak"]), goal_just_reached=goal > 0 and before < goal <= after)
