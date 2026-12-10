"""Historia odpowiedzi (FR-07), statystyki (FR-08), powtórka (FR-09), reset (FR-15),
pseudonimizacja (NFR-08)."""

from datetime import date, datetime, timezone

from conftest import make_question

from config import ExamConfig
from repositories.memory_repo import InMemoryProgressRepository
from services.progress_service import ProgressService, compute_stats, pseudonymize, select_due_questions
from services.scoring_service import ExamAnswer, score_exam


def _answer(qid, correct, ts, category="znaki"):
    return {"kind": "answer", "questionId": qid, "category": category, "correct": correct, "ts": ts}


def _exam(score, passed, ts):
    return {"kind": "exam", "score": score, "passed": passed, "ts": ts}


def test_pseudonymize_is_stable_salted_and_hides_raw_id():
    a = pseudonymize("webchat", "dl_123", "sol")
    assert a == pseudonymize("webchat", "dl_123", "sol")
    assert a != pseudonymize("webchat", "dl_123", "inna-sol")
    assert a != pseudonymize("msteams", "dl_123", "sol")
    assert a.startswith("u-") and "dl_123" not in a and len(a) == 34


def test_compute_stats_overall_and_per_category():
    attempts = [
        _answer("Q1", True, "2026-01-01T10:00:00Z"),
        _answer("Q1", False, "2026-01-01T10:01:00Z"),
        _answer("Q2", True, "2026-01-01T10:02:00Z"),
        _answer("Q3", False, "2026-01-01T10:03:00Z", category="predkosc"),
    ]
    stats = compute_stats(attempts)
    assert (stats.answers, stats.correct, stats.pct, stats.distinct_questions) == (4, 2, 50, 3)
    assert stats.categories["znaki"].pct == 67
    assert stats.categories["predkosc"].pct == 0
    # Dział z mniej niż 3 odpowiedziami nie jest uznawany za najsłabszy (przypadek).
    assert stats.weakest_category == "znaki"


def test_compute_stats_exams():
    attempts = [
        _exam(70, True, "2026-01-01T10:00:00Z"),
        _exam(60, False, "2026-01-02T10:00:00Z"),
        _exam(72, True, "2026-01-03T10:00:00Z"),
    ]
    stats = compute_stats(attempts)
    assert (stats.exam_count, stats.exams_passed, stats.best_exam, stats.last_exam) == (3, 2, 72, 72)
    assert not stats.recent_exams_passed
    stats = compute_stats(attempts + [_exam(69, True, "2026-01-04"), _exam(74, True, "2026-01-05")])
    assert stats.recent_exams_passed


def test_weakest_category_none_when_everything_correct():
    attempts = [_answer(f"Q{i}", True, f"2026-01-01T10:0{i}:00Z") for i in range(3)]
    assert compute_stats(attempts).weakest_category is None


UTC = timezone.utc


def test_leitner_new_mistakes_are_due_immediately_and_known_questions_wait():
    attempts = [
        # Q1: dwa błędy -> pudełko 1, do powtórki od razu
        _answer("Q1", False, "2026-01-01T10:00:00Z"),
        _answer("Q1", False, "2026-01-01T10:01:00Z"),
        # Q2: jeden błąd -> pudełko 1
        _answer("Q2", False, "2026-01-01T10:02:00Z"),
        # Q3: błąd, potem poprawka -> pudełko 2, wraca dopiero jutro
        _answer("Q3", False, "2026-01-01T10:03:00Z"),
        _answer("Q3", True, "2026-01-01T10:04:00Z"),
        # Q4: zawsze dobrze -> nie trafia do powtórek
        _answer("Q4", True, "2026-01-01T10:05:00Z"),
    ]
    plan = select_due_questions(attempts, today=date(2026, 1, 1), tz=UTC)
    assert plan.question_ids == ["Q1", "Q2"]
    assert plan.next_due == date(2026, 1, 2)
    assert select_due_questions(attempts, today=date(2026, 1, 1), tz=UTC, limit=1).question_ids == ["Q1"]
    assert select_due_questions(attempts, today=date(2026, 1, 2), tz=UTC).question_ids == ["Q1", "Q2", "Q3"]


def test_leitner_intervals_grow_and_mastered_question_leaves_review():
    days = ["2026-01-01", "2026-01-02", "2026-01-05", "2026-01-12", "2026-01-26"]
    attempts = [_answer("Q1", False, "2026-01-01T08:00:00Z")]
    expected_next = [date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 12), date(2026, 1, 26), None]
    for day, next_due in zip(days, expected_next, strict=True):
        assert select_due_questions(attempts, today=date.fromisoformat(day), tz=UTC).question_ids == ["Q1"]
        attempts.append(_answer("Q1", True, f"{day}T09:00:00Z"))
        plan = select_due_questions(attempts, today=date.fromisoformat(day), tz=UTC)
        assert plan.question_ids == [] and plan.next_due == next_due


def test_leitner_early_correct_answer_does_not_promote_but_mistake_resets():
    attempts = [
        _answer("Q1", False, "2026-01-01T08:00:00Z"),
        _answer("Q1", True, "2026-01-01T08:01:00Z"),  # pudełko 2, termin 2 stycznia
        _answer("Q1", True, "2026-01-01T08:02:00Z"),  # przed terminem: bez awansu
    ]
    plan = select_due_questions(attempts, today=date(2026, 1, 1), tz=UTC)
    assert plan.question_ids == [] and plan.next_due == date(2026, 1, 2)
    attempts.append(_answer("Q1", False, "2026-01-01T08:03:00Z"))  # błąd: z powrotem do pudełka 1
    assert select_due_questions(attempts, today=date(2026, 1, 1), tz=UTC).question_ids == ["Q1"]


def test_leitner_oldest_overdue_lower_box_first():
    attempts = [
        _answer("Q1", False, "2026-01-01T08:00:00Z"),
        _answer("Q1", True, "2026-01-01T08:01:00Z"),  # pudełko 2, termin 2.01
        _answer("Q2", False, "2026-01-03T08:00:00Z"),  # pudełko 1
        _answer("Q3", False, "2026-01-01T08:00:00Z"),
        _answer("Q3", True, "2026-01-01T08:01:00Z"),
        _answer("Q3", True, "2026-01-02T08:01:00Z"),  # pudełko 3, termin 5.01
    ]
    plan = select_due_questions(attempts, today=date(2026, 1, 10), tz=UTC)
    assert plan.question_ids == ["Q2", "Q1", "Q3"]
    assert select_due_questions([], today=date(2026, 1, 1), tz=UTC).question_ids == []
    assert select_due_questions([], today=date(2026, 1, 1), tz=UTC).next_due is None


async def test_review_plan_uses_polish_calendar_days():
    clock = Clock("2026-12-10T21:30:00+00:00")  # 22:30 w Polsce
    service = ProgressService(InMemoryProgressRepository(), clock=clock)
    question = make_question("Q-1")
    await service.record_answer("u-1", question, "NIE", False, 100, "learn")
    await service.record_answer("u-1", question, "TAK", True, 100, "review")
    assert (await service.review_plan("u-1")).question_ids == []
    clock.set("2026-12-10T23:30:00+00:00")  # 00:30 w Polsce, już 11 grudnia
    plan = await service.review_plan("u-1")
    assert plan.question_ids == ["Q-1"]


async def test_record_answer_stores_full_history():
    repo = InMemoryProgressRepository()
    service = ProgressService(repo)
    question = make_question("Q-7", category="predkosc")
    await service.record_answer("u-1", question, "NIE", False, 4200, "learn")
    [attempt] = await repo.list_attempts("u-1")
    assert attempt["questionId"] == "Q-7" and attempt["given"] == "NIE"
    assert attempt["correct"] is False and attempt["timeMs"] == 4200 and attempt["mode"] == "learn"
    assert attempt["category"] == "predkosc" and attempt["ts"].endswith("Z")
    user = await repo.get_user("u-1")
    assert user["totalAnswers"] == 1 and "name" not in user


async def test_record_exam_saves_answers_and_result(exam_config: ExamConfig):
    repo = InMemoryProgressRepository()
    service = ProgressService(repo)
    questions = [make_question("Q-A", points=3), make_question("Q-B", points=2)]
    answers = {"Q-A": ExamAnswer("Q-A", "TAK", 1000), "Q-B": ExamAnswer("Q-B", "NIE", 2000)}
    result = score_exam(questions, answers, exam_config)
    await service.record_exam("u-1", questions, answers, result)
    attempts = await repo.list_attempts("u-1")
    assert [a["kind"] for a in attempts] == ["answer", "answer", "exam"]
    exam = attempts[-1]
    assert exam["score"] == 3 and exam["wrongIds"] == ["Q-B"] and exam["passed"] is False
    assert (await repo.get_user("u-1"))["totalExams"] == 1
    stats = await service.stats("u-1")
    assert stats.exam_count == 1 and stats.answers == 2


async def test_reset_removes_all_user_data_only():
    repo = InMemoryProgressRepository()
    service = ProgressService(repo)
    await service.record_answer("u-1", make_question(), "TAK", True, 100, "learn")
    await service.record_answer("u-2", make_question(), "TAK", True, 100, "learn")
    assert await service.reset("u-1") == 2  # odpowiedź + profil
    assert await repo.list_attempts("u-1") == [] and await repo.get_user("u-1") is None
    assert len(await repo.list_attempts("u-2")) == 1


async def test_review_plan_from_repository():
    repo = InMemoryProgressRepository()
    service = ProgressService(repo)
    await service.record_answer("u-1", make_question("Q-1"), "NIE", False, 100, "learn")
    await service.record_answer("u-1", make_question("Q-2"), "TAK", True, 100, "learn")
    assert (await service.review_plan("u-1")).question_ids == ["Q-1"]


# --- Cel dzienny i seria dni nauki ---


class Clock:
    def __init__(self, iso: str):
        self.now = datetime.fromisoformat(iso)

    def __call__(self) -> datetime:
        return self.now

    def set(self, iso: str) -> None:
        self.now = datetime.fromisoformat(iso)


async def test_daily_goal_counts_answers_and_is_reported_once():
    service = ProgressService(InMemoryProgressRepository(), daily_goal=2, clock=Clock("2026-12-10T10:00:00+00:00"))
    question = make_question()
    days = [await service.record_answer("u-1", question, "TAK", True, 100, "learn") for _ in range(3)]
    assert [d.answers_today for d in days] == [1, 2, 3]
    assert [d.goal_just_reached for d in days] == [False, True, False]
    assert [d.goal_met for d in days] == [False, True, True]
    assert days[-1].streak == 1 and days[-1].goal == 2


async def test_streak_grows_on_consecutive_days_and_resets_after_gap():
    clock = Clock("2026-12-10T09:00:00+00:00")
    service = ProgressService(InMemoryProgressRepository(), clock=clock)
    question = make_question()
    for day in ("10", "11", "12"):
        clock.set(f"2026-12-{day}T09:00:00+00:00")
        daily = await service.record_answer("u-1", question, "TAK", True, 100, "learn")
        assert daily.answers_today == 1
    assert daily.streak == 3
    clock.set("2026-12-14T09:00:00+00:00")  # 13 grudnia bez nauki
    assert (await service.record_answer("u-1", question, "TAK", True, 100, "learn")).streak == 1


async def test_day_changes_at_polish_midnight():
    clock = Clock("2026-12-10T22:00:00+00:00")  # 23:00 w Polsce (UTC+1)
    service = ProgressService(InMemoryProgressRepository(), clock=clock)
    question = make_question()
    await service.record_answer("u-1", question, "TAK", True, 100, "learn")
    clock.set("2026-12-10T23:30:00+00:00")  # 00:30 11 grudnia w Polsce
    daily = await service.record_answer("u-1", question, "TAK", True, 100, "learn")
    assert (daily.answers_today, daily.streak) == (1, 2)


async def test_daily_status_for_progress_view():
    clock = Clock("2026-12-10T09:00:00+00:00")
    service = ProgressService(InMemoryProgressRepository(), daily_goal=20, clock=clock)
    empty = await service.daily("u-1")
    assert (empty.answers_today, empty.goal, empty.streak) == (0, 20, 0)
    await service.record_answer("u-1", make_question(), "TAK", True, 100, "learn")
    assert (await service.daily("u-1")).answers_today == 1
    clock.set("2026-12-11T09:00:00+00:00")  # wczoraj była nauka: seria trwa, dziś jeszcze 0
    today = await service.daily("u-1")
    assert (today.answers_today, today.streak) == (0, 1)
    clock.set("2026-12-12T09:00:00+00:00")  # dzień przerwy: seria przepadła
    assert (await service.daily("u-1")).streak == 0


async def test_exam_answers_count_toward_daily_goal(exam_config: ExamConfig):
    service = ProgressService(InMemoryProgressRepository(), daily_goal=2, clock=Clock("2026-12-10T09:00:00+00:00"))
    questions = [make_question("Q-A"), make_question("Q-B")]
    answers = {q["id"]: ExamAnswer(q["id"], "TAK", 1000) for q in questions}
    daily = await service.record_exam("u-1", questions, answers, score_exam(questions, answers, exam_config))
    assert (daily.answers_today, daily.goal_just_reached) == (2, True)
