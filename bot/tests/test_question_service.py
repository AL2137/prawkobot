"""Baza pytań: walidacja (FR-14), losowanie do nauki (FR-02), zestaw egzaminu (FR-05),
wyszukiwanie kontekstu dla eksperta (FR-10)."""

import random
from collections import Counter

import pytest
from conftest import QUESTIONS_FILE, ListQuestionRepository, make_question

from repositories.memory_repo import JsonQuestionRepository
from services.question_service import (
    NotEnoughQuestionsError,
    QuestionService,
    keywords,
    strip_diacritics,
    validate_question,
)


@pytest.fixture
def service(exam_config):
    return QuestionService(JsonQuestionRepository(QUESTIONS_FILE), exam_config, rng=random.Random(42))


def test_sample_database_is_valid(sample_questions):
    problems = {q["id"]: validate_question(q) for q in sample_questions if validate_question(q)}
    assert problems == {}
    assert len({q["id"] for q in sample_questions}) == len(sample_questions)


@pytest.mark.parametrize(
    "change, error",
    [
        ({"type": "quiz"}, "type"),
        ({"correct": "C"}, "correct"),
        ({"points": 5}, "points"),
        ({"text": "  "}, "pusta"),
        ({"answers": {"TAK": "Tak"}}, "answers"),
        ({"media": {"altText": "bez url"}}, "media"),
    ],
)
def test_validate_question_reports_errors(change, error):
    question = make_question()
    question.update(change)
    assert any(error in e for e in validate_question(question))


def test_validate_question_missing_fields():
    assert "brak pola correct" in validate_question({"id": "x", "category": "znaki", "type": "basic"})


async def test_invalid_questions_are_skipped_on_load(exam_config):
    broken = make_question("Q-BAD", correct="X")
    service = QuestionService(ListQuestionRepository([make_question("Q-OK"), broken]), exam_config)
    assert [q["id"] for q in await service.all_questions()] == ["Q-OK"]


async def test_categories_have_counts(service, sample_questions):
    categories = dict(await service.categories())
    assert sum(categories.values()) == len(sample_questions)
    assert categories["znaki"] == sum(1 for q in sample_questions if q["category"] == "znaki")


async def test_learning_question_from_chosen_category_without_repeats(service):
    asked = []
    for _ in range(6):
        question, reset = await service.next_learning_question("predkosc", asked)
        assert question["category"] == "predkosc" and not reset
        asked.append(question["id"])
    assert len(set(asked)) == 6
    # Pula wyczerpana: losowanie od nowa z informacją dla użytkownika.
    question, reset = await service.next_learning_question("predkosc", asked)
    assert reset and question["category"] == "predkosc"


async def test_learning_question_unknown_category(service):
    assert await service.next_learning_question("nie-ma-takiego") == (None, False)


async def test_build_exam_structure(service):
    exam = await service.build_exam()
    assert len(exam) == 32
    assert [q["type"] for q in exam] == ["basic"] * 20 + ["specialist"] * 12
    assert Counter(q["points"] for q in exam[:20]) == {3: 10, 2: 6, 1: 4}
    assert Counter(q["points"] for q in exam[20:]) == {3: 6, 2: 4, 1: 2}
    assert sum(q["points"] for q in exam) == 74
    assert len({q["id"] for q in exam}) == 32


async def test_build_exam_is_random(exam_config):
    service = QuestionService(JsonQuestionRepository(QUESTIONS_FILE), exam_config)
    sets = {tuple(sorted(q["id"] for q in await service.build_exam())) for _ in range(5)}
    assert len(sets) > 1


async def test_build_exam_not_enough_questions(exam_config):
    service = QuestionService(ListQuestionRepository([make_question()]), exam_config)
    with pytest.raises(NotEnoughQuestionsError) as error:
        await service.build_exam()
    assert ("basic", 3) in error.value.missing
    assert "podstawowe za 3 pkt: jest 1, potrzeba 10" in error.value.describe()


def test_keywords_ignore_diacritics_and_stopwords():
    assert strip_diacritics("Łódź żółć") == "Lodz zolc"
    assert keywords("Kto ma pierwszeństwo na skrzyżowaniu?") == ["pierw", "skrzy"]


async def test_search_finds_related_questions(service):
    results = await service.search("Kto ma pierwszeństwo na skrzyżowaniu równorzędnym?")
    assert results and results[0]["category"] == "pierwszenstwo"
    assert await service.search("banan") == []
    assert await service.search("a i w") == []


async def test_cache_reloads_after_expiry(exam_config):
    repo = ListQuestionRepository([make_question("Q-1")])
    service = QuestionService(repo, exam_config, cache_seconds=0)
    assert len(await service.all_questions()) == 1
    await repo.upsert_questions([make_question("Q-2")])
    assert len(await service.all_questions()) == 2
