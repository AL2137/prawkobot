"""Dostęp do bazy pytań: losowanie do nauki, zestaw egzaminacyjny, wyszukiwanie dla eksperta."""

from __future__ import annotations

import random
import re
import time
import unicodedata
from collections import Counter
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from config import ExamConfig
from repositories.base import QuestionRepository
from resources.texts_pl import category_name

BASIC_ANSWERS = ("TAK", "NIE")
SPECIALIST_ANSWERS = ("A", "B", "C")
REQUIRED_FIELDS = ("id", "category", "type", "points", "text", "answers", "correct")


class NotEnoughQuestionsError(Exception):
    """Baza nie ma tylu pytań danego typu i punktacji, ile wymaga exam_config (UC2, scenariusz 2a)."""

    def __init__(self, missing: Dict[Tuple[str, int], Tuple[int, int]]):
        self.missing = missing
        super().__init__(self.describe())

    def describe(self) -> str:
        parts = []
        for (question_type, points), (have, need) in sorted(self.missing.items()):
            kind = "podstawowe" if question_type == "basic" else "specjalistyczne"
            parts.append(f"{kind} za {points} pkt: jest {have}, potrzeba {need}")
        return "; ".join(parts)


def validate_question(question: dict) -> List[str]:
    """Zwraca listę błędów w dokumencie pytania (używane przez import FR-14 i przy starcie)."""
    errors = [f"brak pola {name}" for name in REQUIRED_FIELDS if name not in question]
    if errors:
        return errors
    question_type = question["type"]
    if question_type not in ("basic", "specialist"):
        errors.append("type musi mieć wartość basic lub specialist")
        return errors
    allowed = BASIC_ANSWERS if question_type == "basic" else SPECIALIST_ANSWERS
    answers = question["answers"]
    if not isinstance(answers, dict) or set(answers) != set(allowed):
        errors.append(f"answers musi mieć klucze {', '.join(allowed)}")
    if question["correct"] not in allowed:
        errors.append(f"correct musi być jednym z: {', '.join(allowed)}")
    if int(question["points"]) not in (1, 2, 3):
        errors.append("points musi mieć wartość 1, 2 lub 3")
    if not str(question["text"]).strip():
        errors.append("pusta treść pytania")
    media = question.get("media")
    if media and not (isinstance(media, dict) and media.get("url")):
        errors.append("media musi być null albo obiektem z polem url (i altText)")
    return errors


def allowed_answers(question: dict) -> Sequence[str]:
    return BASIC_ANSWERS if question["type"] == "basic" else SPECIALIST_ANSWERS


# --- Proste wyszukiwanie pełnotekstowe dla trybu „Zapytaj eksperta” ---

_STOPWORDS = {
    "a",
    "aby",
    "albo",
    "ale",
    "bez",
    "by",
    "co",
    "czy",
    "dla",
    "do",
    "gdy",
    "i",
    "ich",
    "jak",
    "jaka",
    "jaki",
    "jakie",
    "jest",
    "jestem",
    "kiedy",
    "kto",
    "ktora",
    "ktory",
    "lub",
    "ma",
    "mam",
    "mi",
    "mnie",
    "moge",
    "moze",
    "mozna",
    "na",
    "nie",
    "o",
    "od",
    "po",
    "pod",
    "przed",
    "przy",
    "sie",
    "sa",
    "tak",
    "to",
    "trzeba",
    "w",
    "we",
    "z",
    "za",
    "ze",
    "zeby",
    "musze",
    "powinienem",
    "powinnam",
    "wolno",
    "prosze",
    "jesli",
    "jezeli",
    "oraz",
    "tym",
    "ten",
    "ta",
}


def strip_diacritics(text: str) -> str:
    text = text.replace("ł", "l").replace("Ł", "L")
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def keywords(text: str) -> List[str]:
    """Słowa kluczowe bez polskich znaków, skrócone do 5 liter (proste ujednolicenie odmiany)."""
    words = re.findall(r"[a-z0-9]+", strip_diacritics(text.lower()))
    return [w[:5] for w in words if len(w) > 2 and w not in _STOPWORDS]


class QuestionService:
    """Trzyma pytania w pamięci (odświeżane co cache_seconds), bo baza jest mała, a odpowiedź
    bez AI ma mieścić się w 1 s (NFR-01)."""

    def __init__(
        self,
        repository: QuestionRepository,
        exam_config: ExamConfig,
        cache_seconds: int = 300,
        rng: Optional[random.Random] = None,
    ):
        self._repository = repository
        self._config = exam_config
        self._cache_seconds = cache_seconds
        self._rng = rng or random.Random()
        self._questions: Dict[str, dict] = {}
        self._loaded_at = 0.0
        self._index: Dict[str, Counter] = {}

    async def _ensure_loaded(self) -> None:
        if self._questions and time.monotonic() - self._loaded_at < self._cache_seconds:
            return
        questions = await self._repository.list_questions()
        self._questions = {q["id"]: q for q in questions if not validate_question(q)}
        self._index = {qid: Counter(keywords(self._search_text(q))) for qid, q in self._questions.items()}
        self._loaded_at = time.monotonic()

    @staticmethod
    def _search_text(question: dict) -> str:
        answers = " ".join(question["answers"].values()) if question["type"] == "specialist" else ""
        return " ".join(
            [
                question["text"],
                answers,
                question.get("staticExplanation") or "",
                category_name(question["category"]),
            ]
        )

    async def all_questions(self) -> List[dict]:
        await self._ensure_loaded()
        return list(self._questions.values())

    async def get(self, question_id: str) -> Optional[dict]:
        await self._ensure_loaded()
        return self._questions.get(question_id)

    async def get_many(self, question_ids: Iterable[str]) -> List[dict]:
        await self._ensure_loaded()
        return [self._questions[qid] for qid in question_ids if qid in self._questions]

    async def categories(self) -> List[Tuple[str, int]]:
        """Lista (id kategorii, liczba pytań) w kolejności alfabetycznej nazw wyświetlanych."""
        await self._ensure_loaded()
        counts = Counter(q["category"] for q in self._questions.values())
        return sorted(counts.items(), key=lambda item: category_name(item[0]))

    async def next_learning_question(
        self, category: str, exclude_ids: Iterable[str] = ()
    ) -> Tuple[Optional[dict], bool]:
        """Losuje pytanie z kategorii (FR-02), unikając już zadanych. Zwraca (pytanie, czy_zresetowano),
        gdzie drugi element mówi, że pula się wyczerpała i losowanie zaczęło się od nowa."""
        await self._ensure_loaded()
        pool = [q for q in self._questions.values() if q["category"] == category]
        if not pool:
            return None, False
        excluded = set(exclude_ids)
        fresh = [q for q in pool if q["id"] not in excluded]
        if fresh:
            return self._rng.choice(fresh), False
        return self._rng.choice(pool), True

    async def build_exam(self) -> List[dict]:
        """Losuje zestaw egzaminacyjny wg exam_config: najpierw pytania podstawowe, potem
        specjalistyczne, z dokładnym rozkładem punktów (rozdz. 1.6 dokumentu 01)."""
        await self._ensure_loaded()
        missing: Dict[Tuple[str, int], Tuple[int, int]] = {}
        selected: List[dict] = []
        for question_type in ("basic", "specialist"):
            type_cfg = self._config.for_type(question_type)
            part: List[dict] = []
            for points, needed in sorted(type_cfg.points_distribution.items(), reverse=True):
                pool = [
                    q for q in self._questions.values() if q["type"] == question_type and int(q["points"]) == points
                ]
                if len(pool) < needed:
                    missing[(question_type, points)] = (len(pool), needed)
                    continue
                part.extend(self._rng.sample(pool, needed))
            self._rng.shuffle(part)
            selected.extend(part)
        if missing:
            raise NotEnoughQuestionsError(missing)
        return selected

    async def search(self, text: str, limit: int = 3, min_score: float = 1.0) -> List[dict]:
        """Najbardziej pasujące pytania do swobodnego pytania użytkownika (kontekst dla FR-10)."""
        await self._ensure_loaded()
        query = set(keywords(text))
        if not query:
            return []
        scored = []
        for qid, index in self._index.items():
            score = sum(1.0 + 0.2 * min(index[word], 3) for word in query if word in index)
            if score >= min_score:
                scored.append((score, qid))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [self._questions[qid] for _, qid in scored[:limit]]
