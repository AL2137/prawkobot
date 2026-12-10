"""Testy dialogowe całego bota na Bot Framework TestAdapter (rozdz. 9: poziom „dialogowe”).

Każdy test to scenariusz rozmowy z wymagania lub historyjki użytkownika. Kliknięcia
przycisków wysyłają te same dane (value z cid i qid), które wysyła Web Chat.
"""

import pytest
from botbuilder.schema import ActivityTypes
from conftest import BotHarness, button_titles, card_qid, card_text, last_card

from dialogs import exam_dialog
from repositories.memory_repo import InMemoryReportRepository
from services.progress_service import ProgressService
from services.rate_limit import RateLimiter
from services.report_service import ReportService


async def start_exam(h: BotHarness):
    out = await h.join()
    return await h.click(out, action="exam")


# --- FR-01: powitanie i menu ---


async def test_welcome_card_with_menu_and_privacy_notice(harness):
    out = await harness.join()
    card = last_card(out)
    assert card["body"][0]["text"].startswith("Cześć! Jestem PrawkoBot")
    assert "pseudonimowy identyfikator" in card_text(out)
    assert len(button_titles(card)) == 6
    assert card["version"] == "1.3"


async def test_webchat_join_event_sends_welcome(harness):
    out = await harness.event("webchat/join")
    assert "Cześć! Jestem PrawkoBot" in card_text(out)


async def test_first_message_with_intent_starts_mode_directly(harness):
    out = await harness.send("chcę zrobić egzamin")
    assert "Egzamin próbny" in out[0].text


# --- FR-02, FR-03, FR-04, US-01, US-02: nauka tematyczna ---


async def test_learning_series_of_10_in_chosen_category(harness):
    out = await harness.join()
    out = await harness.click(out, action="learn")
    assert "Wybierz dział" in card_text(out)
    out = await harness.click(out, category="znaki")
    for i in range(10):
        question = await harness.current_question(out)
        assert question["category"] == "znaki"
        assert f"pytanie {i + 1}" in card_text(out)
        feedback, _ = await harness.answer(out, correct=i % 2 == 0)
        text = card_text(feedback)
        assert ("Dobrze" in text) == (i % 2 == 0)
        assert "Poprawna odpowiedź" in text
        assert "Wyjaśnienie z bazy pytań" in text  # bez AI: statyczne wyjaśnienie (NFR-17)
        out = await harness.click(feedback, action="next")
    assert "Seria ukończona" in card_text(out) and "5 z 10" in card_text(out)
    out = await harness.click(out, action="continue")
    assert card_qid(last_card(out))


async def test_learning_category_typed_as_text(harness):
    await harness.send("nauka")
    out = await harness.send("prędkość")
    assert (await harness.current_question(out))["category"] == "predkosc"


async def test_typed_answers_and_invalid_answer(harness):
    await harness.send("nauka")
    out = await harness.send("znaki")
    question = await harness.current_question(out)
    retry = await harness.send("może")
    assert retry[0].text.startswith("Odpowiedz")
    feedback = await harness.send(question["correct"].lower())
    assert "Dobrze" in card_text(feedback)


async def test_specialist_question_has_abc_buttons(harness):
    await harness.send("nauka")
    out = await harness.send("znaki")
    for _ in range(12):
        question = await harness.current_question(out)
        if question["type"] == "specialist":
            assert button_titles(last_card(out)) == ["A", "B", "C"]
            return
        feedback, _ = await harness.answer(out)
        out = await harness.click(feedback, action="next")
    pytest.skip("W wylosowanej serii nie było pytania specjalistycznego")


# --- Aktualność przycisków (karta ze starszej wiadomości) ---


async def test_stale_buttons_are_ignored(harness):
    welcome = await harness.join()
    categories = await harness.click(welcome, action="learn")
    stale = await harness.click(welcome, action="exam")
    assert len(stale) == 1 and "starszej wiadomości" in stale[0].text
    out = await harness.click(categories, category="znaki")
    stale = await harness.click(categories, category="predkosc")
    assert "starszej wiadomości" in stale[0].text
    # Odpowiedź na inne pytanie niż bieżące (bez cid, np. z innego klienta).
    wrong_qid = await harness.send(value={"answer": "TAK", "qid": "Q-9999"})
    assert "wcześniejszego pytania" in wrong_qid[0].text
    assert card_qid(last_card(out))


# --- FR-12: polecenia globalne ---


async def test_help_mid_dialog_keeps_current_question(harness):
    await harness.send("nauka")
    out = await harness.send("znaki")
    question = await harness.current_question(out)
    help_out = await harness.send("pomoc")
    assert "Jak ze mną rozmawiać" in help_out[0].text
    feedback = await harness.send(question["correct"])
    assert "Dobrze" in card_text(feedback)


async def test_menu_and_cancel_return_to_menu(harness):
    await harness.send("nauka")
    out = await harness.send("menu")
    assert "Co robimy?" in card_text(out)
    await harness.send("nauka")
    await harness.send("znaki")
    out = await harness.send("anuluj")
    assert out[0].text == "Przerwano. Wracamy do menu."


async def test_not_understood(harness):
    await harness.send("menu")
    out = await harness.send("banan")
    assert "Nie do końca rozumiem" in out[0].text


# --- FR-05, FR-06, US-03, UC2: egzamin ---


async def test_full_exam_scoring_summary_and_mistakes_review(harness):
    out = await start_exam(harness)
    assert "Liczba pytań: 32" in out[0].text and "próg zaliczenia 68 pkt" in out[0].text
    asked = []
    for i in range(32):
        text = card_text(out)
        assert f"pytanie {i + 1}/32" in text
        assert "Dobrze" not in text and "Niestety" not in text  # brak informacji o poprawności w trakcie
        assert "Limit czasu" in text
        out, question = await harness.answer(out, correct=i >= 2)
        asked.append(question)
    assert [q["type"] for q in asked] == ["basic"] * 20 + ["specialist"] * 12
    assert sum(q["points"] for q in asked) == 74
    score = 74 - asked[0]["points"] - asked[1]["points"]
    summary = card_text(out)
    assert f"Wynik: {score} z 74 pkt" in summary
    assert ("NIEZDANY" in summary) == (score < 68)
    assert "Błędne odpowiedzi: 2 z 32" in summary
    out = await harness.click(out, action="mistakes")
    assert "Błąd 1/2" in card_text(out) and asked[0]["text"] in card_text(out)
    out = await harness.click(out, action="next")
    assert "Błąd 2/2" in card_text(out)
    out = await harness.click(out, action="next")
    assert out[0].text == "To wszystkie błędy z tego egzaminu."
    # FR-07: zapisane 32 odpowiedzi i wynik egzaminu.
    [user_attempts] = harness.progress_repo._attempts.values()
    assert sum(a["kind"] == "answer" and a["mode"] == "exam" for a in user_attempts) == 32
    assert sum(a["kind"] == "exam" for a in user_attempts) == 1


async def test_exam_without_mistakes(harness):
    out = await start_exam(harness)
    for _ in range(32):
        out, _ = await harness.answer(out)
    text = card_text(out)
    assert "ZDANY" in text and "Bezbłędnie" in text and "74 z 74" in text


async def test_exam_no_going_back_old_question_button(harness):
    out = await start_exam(harness)
    first = out
    out, _ = await harness.answer(out)
    stale = await harness.answer(first)
    assert "starszej wiadomości" in stale[0][0].text
    assert "pytanie 2/32" in card_text(out)


async def test_exam_abort_with_confirmation_saves_nothing(harness):
    out = await start_exam(harness)
    out, _ = await harness.answer(out)
    confirm = await harness.send("przerwij")
    assert "przerwać egzamin" in card_text(confirm)
    out = await harness.click(confirm, answer="nie")
    assert out[0].text == "Kontynuujemy egzamin." and "pytanie 2/32" in card_text(out)
    confirm = await harness.send("menu")
    out = await harness.click(confirm, answer="tak")
    assert "Egzamin przerwany" in out[0].text and "Co robimy?" in card_text(out)
    assert harness.progress_repo._attempts == {}  # UC2 4b: brak zapisu przerwanego egzaminu


async def test_exam_menu_buttons_do_not_switch_mode(harness):
    welcome = await harness.join()
    out = await harness.click(welcome, action="exam")
    # Wpisane „nauka” podczas egzaminu nie przełącza trybu, tylko prosi o odpowiedź.
    retry = await harness.send("nauka")
    assert retry[0].text.startswith("Odpowiedz")
    assert card_qid(last_card(out))


async def test_exam_answer_after_time_limit_counts_as_wrong(harness, monkeypatch):
    out = await start_exam(harness)
    real_time = exam_dialog.time.time
    monkeypatch.setattr(exam_dialog.time, "time", lambda: real_time() + 100)
    out, _ = await harness.answer(out, correct=True)
    assert "Czas minął" in out[0].text
    monkeypatch.setattr(exam_dialog.time, "time", real_time)
    for _ in range(31):
        out, _ = await harness.answer(out)
    assert "w tym 1 po czasie" in card_text(out)


async def test_exam_resume_after_abort_question_keeps_running_time(harness, monkeypatch):
    """Rezygnacja z przerwania nie odnawia limitu czasu pytania: na egzaminie czas biegnie dalej."""
    clock = [1_000_000.0]
    monkeypatch.setattr(exam_dialog.time, "time", lambda: clock[0])
    out = await start_exam(harness)  # pytanie 1, limit 35 s (+3 s marginesu)
    clock[0] += 30
    confirm = await harness.send("przerwij")
    out = await harness.click(confirm, answer="nie")
    assert "pytanie 1/32" in card_text(out)
    clock[0] += 10  # razem 40 s od pokazania pytania
    out, _ = await harness.answer(out, correct=True)
    assert any("Czas minął" in (activity.text or "") for activity in out)


async def test_help_during_exam_reminds_about_time(harness):
    await start_exam(harness)
    out = await harness.send("pomoc")
    assert "czas na odpowiedź biegnie" in card_text(out)


# --- FR-08: postępy ---


async def test_progress_empty_then_with_stats(harness):
    out = await harness.send("moje postępy")
    assert "Nie masz jeszcze żadnych odpowiedzi" in card_text(out)
    await harness.send("nauka")
    out = await harness.send("znaki")
    for correct in (True, False, False):
        feedback, _ = await harness.answer(out, correct=correct)
        out = await harness.click(feedback, action="next")
    out = await harness.send("menu")
    out = await harness.click(out, action="progress")
    text = card_text(out)
    assert "Odpowiedzi: 3, poprawnych: 33%" in text
    assert "Znaki drogowe" in text and "Najsłabszy dział: Znaki drogowe" in text
    assert "Nie masz jeszcze żadnego egzaminu" in text


# --- FR-09: powtórka słabych stron ---


async def test_review_of_wrong_answers(harness):
    out = await harness.send("powtórka")
    assert "Nie mam jeszcze czego powtarzać" in out[0].text
    await harness.send("nauka")
    out = await harness.send("predkosc")
    wrong_ids = set()
    for _ in range(3):
        feedback, question = await harness.answer(out, correct=False)
        wrong_ids.add(question["id"])
        out = await harness.click(feedback, action="next")
    await harness.send("menu")
    out = await harness.send("powtórka")
    assert "Liczba pytań do powtórki: 3" in out[0].text
    for _ in range(3):
        assert (await harness.current_question(out))["id"] in wrong_ids
        feedback, _ = await harness.answer(out, correct=True)
        out = await harness.send("dalej")
    assert "Poprawnie: 3 z 3" in out[0].text
    # Leitner: poprawione pytania wracają dopiero jutro.
    out = await harness.send("powtórka")
    assert "Na dziś nie masz nic do powtórki" in out[0].text and "jutro" in out[0].text


# --- FR-10, FR-13, NFR-17: zapytaj eksperta ---


async def test_expert_without_ai_shows_database_matches(harness):
    out = await harness.send("Kto ma pierwszeństwo na skrzyżowaniu równorzędnym?")
    text = card_text(out)
    assert "Asystent AI jest teraz niedostępny" in text and "prawej" in text
    out = await harness.send("jaka będzie jutro pogoda w Krakowie?")
    assert "nie znalazłem w bazie nic" in card_text(out)
    out = await harness.click(out, action="ask")
    assert "Zadaj pytanie" in out[0].text


async def test_expert_with_ai_answer_and_off_topic_refusal():
    h = BotHarness(ai_mode="ok")
    out = await h.send("Czy mogę jechać 60 km/h w nocy w mieście?")
    assert any(a.type == ActivityTypes.typing for a in out)  # NFR-02
    text = card_text(out)
    assert "wyjaśnienie AI" in text and "charakter edukacyjny" in text
    out = await h.send("jaka będzie pogoda jutro?")
    assert "tylko o przepisach ruchu drogowego" in card_text(out)


async def test_expert_too_long_question():
    h = BotHarness(ai_mode="ok")
    await h.send("zapytaj eksperta")
    out = await h.send("Czy " + "bardzo " * 100 + "długie pytanie?")
    assert "Skróć je do 500 znaków" in out[0].text
    assert h.ai._client.calls == []


# --- FR-04 z AI i NFR-17 przy awarii AI ---


async def test_learning_feedback_with_ai_explanation():
    h = BotHarness(ai_mode="ok")
    await h.send("nauka")
    out = await h.send("znaki")
    feedback, _ = await h.answer(out, correct=False)
    text = card_text(feedback)
    assert "wyjaśnienie AI" in text and "wygenerowane przez AI" in text
    assert any(a.type == ActivityTypes.typing for a in feedback)


@pytest.mark.parametrize("mode", ["fail", "slow"])
async def test_learning_feedback_falls_back_when_ai_fails(mode):
    h = BotHarness(ai_mode=mode)
    await h.send("nauka")
    out = await h.send("predkosc")
    feedback, question = await h.answer(out, correct=True)
    text = card_text(feedback)
    assert question["staticExplanation"][:40] in text and "Wyjaśnienie z bazy pytań" in text


# --- FR-15: reset postępów ---


async def test_reset_progress_requires_confirmation(harness):
    await harness.send("nauka")
    out = await harness.send("znaki")
    await harness.answer(out)
    await harness.send("menu")
    out = await harness.send("wyczyść postępy")
    assert "usunąć wszystkie" in card_text(out)
    out = await harness.click(out, answer="nie")
    assert "niczego nie usunąłem" in out[0].text
    out = await harness.send("wyczyść postępy")
    out = await harness.send("tak")
    assert "usunięte" in out[0].text
    assert harness.progress_repo._attempts == {} and harness.progress_repo._users == {}


# --- NFR-08: pseudonimowy identyfikator w historii ---


async def test_history_uses_pseudonymous_user_id(harness):
    await harness.send("nauka")
    out = await harness.send("znaki")
    await harness.answer(out)
    [user_id] = harness.progress_repo._attempts
    assert user_id.startswith("u-") and "user1" not in user_id


async def test_two_users_have_separate_progress():
    a, b = BotHarness(user_id="anna"), BotHarness(user_id="bartek")
    b.progress_repo = a.progress_repo
    b.services.progress._repository = a.progress_repo
    await a.send("nauka")
    out = await a.send("znaki")
    await a.answer(out)
    out = await b.send("moje postępy")
    assert "Nie masz jeszcze żadnych odpowiedzi" in card_text(out)


async def test_welcome_sent_once_when_join_event_follows_conversation_update(harness):
    first = await harness.join()
    second = await harness.event("webchat/join")
    assert "Cześć! Jestem PrawkoBot" in card_text(first)
    assert second == []


# --- Z-2: limit pytań do eksperta ---


def _expert_calls(h: BotHarness) -> int:
    return sum("Jesteś ekspertem" in call["messages"][0]["content"] for call in h.ai._client.calls)


async def test_expert_questions_limited_per_user():
    h = BotHarness(ai_mode="ok")
    h.services.expert_limiter = RateLimiter(limit=1, window_seconds=3600)
    out = await h.send("Czy mogę jechać 60 km/h w nocy w mieście?")
    assert "wyjaśnienie AI" in card_text(out)
    out = await h.send("A ile wolno na autostradzie?")
    text = card_text(out)
    assert "limit pytań do eksperta" in text and "1 na godzinę" in text
    assert _expert_calls(h) == 1
    assert "menu" in [b.get("action") for b in (a["data"] for a in last_card(out)["actions"])]


async def test_expert_limit_not_applied_without_ai(harness):
    harness.services.expert_limiter = RateLimiter(limit=1, window_seconds=3600)
    for _ in range(2):
        out = await harness.send("Kto ma pierwszeństwo na skrzyżowaniu równorzędnym?")
        assert "prawej" in card_text(out)


# --- Postępy: jednym kliknięciem do najsłabszego działu ---


async def _answer_wrong_in(h: BotHarness, category: str, count: int = 3):
    await h.send("nauka")
    out = await h.send(category)
    for _ in range(count):
        feedback, _ = await h.answer(out, correct=False)
        out = await h.click(feedback, action="next")
    return await h.send("menu")


async def test_progress_offers_practice_of_weakest_category(harness):
    out = await _answer_wrong_in(harness, "znaki")
    out = await harness.click(out, action="progress")
    card = last_card(out)
    assert "🎯 Ćwicz: Znaki drogowe" in button_titles(card)
    assert len(card["actions"]) <= 6  # Teams pokazuje do 6 przycisków karty
    out = await harness.click(out, action="learn", category="znaki")
    assert "Znaki drogowe · pytanie 1" in card_text(out)


async def test_progress_without_weak_category_has_no_practice_button(harness):
    out = await harness.send("moje postępy")
    assert not any(title.startswith("🎯") for title in button_titles(last_card(out)))


@pytest.mark.parametrize("typed", ["Prędkość", "prędkość", "predkosc"])
async def test_typed_category_name_starts_learning(typed):
    h = BotHarness()
    out = await h.send(typed)  # pierwsza wiadomość rozmowy
    assert "Prędkość · pytanie 1" in card_text(out)
    await h.send("menu")
    out = await h.send(typed)  # z menu
    assert "Prędkość · pytanie 1" in card_text(out)


# --- Cel dzienny i seria dni nauki ---


async def test_daily_goal_reached_message_and_progress_card():
    h = BotHarness()
    h.services.progress = ProgressService(h.progress_repo, daily_goal=2)
    await h.send("nauka")
    out = await h.send("znaki")
    feedback, _ = await h.answer(out)
    assert "Cel na dziś osiągnięty" not in card_text(feedback)
    out = await h.click(feedback, action="next")
    feedback, _ = await h.answer(out)
    assert "Cel na dziś osiągnięty: 2 pytań" in card_text(feedback)
    out = await h.click(feedback, action="next")
    feedback, _ = await h.answer(out)
    assert "Cel na dziś osiągnięty" not in card_text(feedback)  # gratulacje tylko raz
    out = await h.send("menu")
    out = await h.click(out, action="progress")
    text = card_text(out)
    assert "Cel na dziś osiągnięty: 3/2" in text and "Seria dni nauki z rzędu: 1" in text


async def test_progress_card_shows_daily_goal_progress(harness):
    await harness.send("nauka")
    out = await harness.send("znaki")
    feedback, _ = await harness.answer(out)
    out = await harness.send("menu")
    out = await harness.click(out, action="progress")
    assert f"Cel na dziś: 1/{harness.services.exam.daily_goal} pytań" in card_text(out)


# --- Zgłaszanie błędu w pytaniu ---


def report_harness(limit: int = 10) -> BotHarness:
    h = BotHarness()
    h.report_repo = InMemoryReportRepository()
    h.services.reports = ReportService(h.report_repo, RateLimiter(limit, 3600))
    return h


async def _learn_feedback(h: BotHarness):
    await h.send("nauka")
    out = await h.send("znaki")
    return await h.answer(out, correct=False)


async def test_report_question_error_from_feedback_card():
    h = report_harness()
    feedback, question = await _learn_feedback(h)
    assert "Zgłoś błąd" in button_titles(last_card(feedback))
    out = await h.click(feedback, action="report")
    assert "Opisz krótko" in out[0].text
    out = await h.send("Poprawna odpowiedź powinna brzmieć NIE")
    assert "Dziękuję" in out[0].text
    assert card_qid(last_card(out)) and card_qid(last_card(out)) != question["id"]  # nauka trwa dalej
    [report] = await h.report_repo.list_reports()
    assert report["questionId"] == question["id"] and report["category"] == question["category"]
    assert report["text"] == "Poprawna odpowiedź powinna brzmieć NIE" and report["mode"] == "learn"
    assert report["status"] == "new" and report["ts"].endswith("Z")
    assert "userId" not in report  # zgłoszenie nie zawiera identyfikatora użytkownika


async def test_report_typed_as_text_and_long_description_is_trimmed():
    h = report_harness()
    feedback, _ = await _learn_feedback(h)
    out = await h.send("zgłoś błąd")
    assert "Opisz krótko" in out[0].text
    await h.send("x" * 2000)
    [report] = await h.report_repo.list_reports()
    assert len(report["text"]) == 500


async def test_reports_limited_per_user():
    h = report_harness(limit=1)
    feedback, _ = await _learn_feedback(h)
    out = await h.click(feedback, action="report")
    out = await h.send("literówka")
    feedback, _ = await h.answer(out, correct=True)
    out = await h.click(feedback, action="report")
    assert "limit zgłoszeń" in out[0].text
    assert card_qid(last_card(out))  # bez pytania o opis: od razu kolejne pytanie
    assert len(await h.report_repo.list_reports()) == 1


async def test_no_report_button_without_report_service(harness):
    feedback, _ = await _learn_feedback(harness)
    assert "Zgłoś błąd" not in button_titles(last_card(feedback))


async def test_report_from_exam_mistakes_review():
    h = report_harness()
    out = await start_exam(h)
    for i in range(32):
        out, question = await h.answer(out, correct=i >= 2)
        if i == 0:
            first_wrong = question
    out = await h.click(out, action="mistakes")
    out = await h.click(out, action="report")
    out = await h.send("nieaktualne zdjęcie")
    assert "Dziękuję" in out[0].text and "Błąd 2/2" in card_text(out)
    [report] = await h.report_repo.list_reports()
    assert report["questionId"] == first_wrong["id"] and report["mode"] == "exam"
