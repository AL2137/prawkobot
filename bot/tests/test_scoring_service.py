"""Punktacja egzaminu i limity czasu (FR-05, US-03, rozdz. 1.6)."""

import pytest
from conftest import make_question

from services.scoring_service import (
    ExamAnswer,
    is_answer_correct,
    is_within_time,
    normalize_answer,
    score_exam,
    time_limit_seconds,
)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("tak", "TAK"),
        (" Tak. ", "TAK"),
        ("t", "TAK"),
        ("yes", "TAK"),
        ("NIE", "NIE"),
        ("n", "NIE"),
        ("b)", "B"),
        ("c!", "C"),
        ("", None),
        (None, None),
    ],
)
def test_normalize_answer(raw, expected):
    assert normalize_answer(raw) == expected


def test_is_answer_correct_uses_key_from_database():
    question = make_question(qtype="specialist", correct="B")
    assert is_answer_correct(question, "b")
    assert not is_answer_correct(question, "A")
    assert not is_answer_correct(question, None)


def test_time_limits_from_config(exam_config):
    basic = make_question(qtype="basic")
    specialist = make_question(qtype="specialist")
    # 20 s na zapoznanie + 15 s na odpowiedź; 50 s dla pytań specjalistycznych.
    assert time_limit_seconds(basic, exam_config) == 35
    assert time_limit_seconds(specialist, exam_config) == 50


def test_time_grace_margin(exam_config):
    basic = make_question(qtype="basic")
    limit_ms = (35 + exam_config.time_grace_seconds) * 1000
    assert is_within_time(basic, limit_ms, exam_config)
    assert not is_within_time(basic, limit_ms + 1, exam_config)


def _full_exam():
    questions = []
    for qtype, distribution in (("basic", {3: 10, 2: 6, 1: 4}), ("specialist", {3: 6, 2: 4, 1: 2})):
        for points, count in distribution.items():
            for i in range(count):
                questions.append(make_question(f"{qtype}-{points}-{i}", qtype=qtype, points=points))
    return questions


def test_all_correct_gives_74_points_and_pass(exam_config):
    questions = _full_exam()
    answers = {q["id"]: ExamAnswer(q["id"], q["correct"], 1000) for q in questions}
    result = score_exam(questions, answers, exam_config)
    assert (result.score, result.max_score, result.total) == (74, 74, 32)
    assert result.passed and result.wrong_count == 0


def test_threshold_68_is_inclusive(exam_config):
    questions = _full_exam()
    answers = {q["id"]: ExamAnswer(q["id"], q["correct"], 1000) for q in questions}
    # Dwa błędy po 3 pkt: 68 pkt to jeszcze ZDANY.
    three_pointers = [q for q in questions if q["points"] == 3][:2]
    for q in three_pointers:
        answers[q["id"]] = ExamAnswer(q["id"], "NIE", 1000)
    result = score_exam(questions, answers, exam_config)
    assert result.score == 68 and result.passed
    # Jeszcze jeden błąd za 1 pkt: 67 pkt to NIEZDANY.
    one_pointer = next(q for q in questions if q["points"] == 1 and q["type"] == "basic")
    answers[one_pointer["id"]] = ExamAnswer(one_pointer["id"], "NIE", 1000)
    result = score_exam(questions, answers, exam_config)
    assert result.score == 67 and not result.passed
    assert result.wrong_count == 3


def test_timed_out_and_missing_answers_score_zero(exam_config):
    questions = _full_exam()[:3]
    answers = {
        questions[0]["id"]: ExamAnswer(questions[0]["id"], questions[0]["correct"], 99_000, timed_out=True),
        questions[1]["id"]: ExamAnswer(questions[1]["id"], questions[1]["correct"], 1000),
    }
    result = score_exam(questions, answers, exam_config)
    assert result.score == questions[1]["points"]
    assert result.timed_out_ids == [questions[0]["id"]]
    assert result.wrong_ids == [questions[0]["id"], questions[2]["id"]]
