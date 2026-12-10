"""Bot działa w różnych kanałach (Web Chat, Teams, Facebook, Telegram, Slack, SMS).

Dialogi budują Adaptive Cards, a warstwa cards/channels.py dopasowuje każdą wychodzącą
wiadomość do możliwości kanału (tabela „Channels reference” Azure AI Bot Service):
- kanały z Adaptive Cards dostają karty; gdy przycisków jest więcej, niż kanał pokaże
  (Teams), grupa przycisków zamienia się w listę rozwijaną;
- Facebook i Telegram pokazują karty jako obrazek bez działających przycisków, więc dostają
  tekst i szybkie odpowiedzi (suggested actions), które wysyłają tekst rozumiany przez bota;
- Slack, SMS i e-mail nie mają szybkich odpowiedzi: dostają tekst z podpowiedzią, co wpisać.
"""

from botbuilder.core import MessageFactory
from botbuilder.schema import Activity
from conftest import BotHarness, all_text, last_card, make_question, suggested

from cards import builders
from cards.channels import ChannelProfile, adapt_activity, button_command, profile_for
from resources import texts_pl as T
from services.progress_service import pseudonymize

CATEGORIES = [(cid, 5) for cid in T.CATEGORY_NAMES]  # 8 działów + przycisk „Menu” = 9 przycisków


def _adapt(attachment, channel_id: str) -> Activity:
    return adapt_activity(MessageFactory.attachment(attachment), profile_for(channel_id))


# --- Profile kanałów ---


def test_profiles_of_known_channels():
    assert profile_for("webchat").adaptive_cards
    assert profile_for("msteams").adaptive_cards and profile_for("msteams").max_card_actions == 6
    assert not profile_for("facebook").adaptive_cards and profile_for("facebook").max_suggested_actions == 11
    assert not profile_for("sms").adaptive_cards and profile_for("sms").max_suggested_actions == 0


def test_unknown_channel_keeps_cards():
    """Nieznany kanał (np. własny klient Direct Line) dostaje karty jak dotąd."""
    assert profile_for("jakis-nowy-kanal") == ChannelProfile()
    assert profile_for(None) == ChannelProfile()


# --- Kanały z kartami: bez zmian ---


def test_webchat_gets_unchanged_card():
    activity = _adapt(builders.categories_card(CATEGORIES), "webchat")
    card = activity.attachments[0].content
    assert len(card["actions"]) == 9
    assert not activity.suggested_actions


# --- Teams: za dużo przycisków -> lista rozwijana ---


def test_teams_category_card_becomes_choice_set():
    activity = _adapt(builders.categories_card(CATEGORIES), "msteams")
    card = activity.attachments[0].content
    assert len(card["actions"]) <= 6
    [choice_set] = [block for block in card["body"] if block["type"] == "Input.ChoiceSet"]
    assert choice_set["id"] == "category"
    assert [c["value"] for c in choice_set["choices"]] == list(T.CATEGORY_NAMES)
    assert any(action["data"].get("action") == "menu" for action in card["actions"])


def test_teams_question_card_unchanged():
    activity = _adapt(builders.question_card(make_question(qtype="specialist"), "Nagłówek"), "msteams")
    card = activity.attachments[0].content
    assert [a["data"]["answer"] for a in card["actions"]] == ["A", "B", "C"]
    assert not any(block["type"] == "Input.ChoiceSet" for block in card["body"])


# --- Facebook: tekst + szybkie odpowiedzi ---


def test_facebook_question_as_text_with_quick_replies():
    question = make_question(qtype="specialist")
    activity = _adapt(builders.question_card(question, "Nauka · pytanie 1"), "facebook")
    assert not activity.attachments
    assert "Nauka · pytanie 1" in activity.text and question["text"] in activity.text
    assert "A) Odpowiedź A" in activity.text and "**" not in activity.text
    assert [a.value for a in activity.suggested_actions.actions] == ["A", "B", "C"]
    assert all(a.type == "imBack" and a.title == a.value for a in activity.suggested_actions.actions)


def test_facebook_category_buttons_send_category_names():
    activity = _adapt(builders.categories_card(CATEGORIES), "facebook")
    values = [a.value for a in activity.suggested_actions.actions]
    assert values[0] == T.CATEGORY_NAMES["znaki"] and values[-1] == T.TEXT_COMMANDS["menu"]
    assert len(values) == len(CATEGORIES) + 1


def test_facebook_quick_replies_fit_20_characters():
    """Messenger przyjmuje napis szybkiej odpowiedzi do 20 znaków: dłuższe skracamy do pełnych słów."""
    activity = _adapt(builders.categories_card(CATEGORIES), "facebook")
    values = [a.value for a in activity.suggested_actions.actions]
    assert all(len(value) <= 20 for value in values)
    assert "Pierwszeństwo" in values and "Bezpieczeństwo" in values  # bez wiszącego „i”


async def test_facebook_every_category_quick_reply_starts_that_category():
    h = BotHarness(channel_id="facebook")
    await h.join()
    out = await h.send(T.TEXT_COMMANDS["learn"])
    # Przyciski działów są w kolejności z QuestionService.categories(), na końcu „Menu”.
    category_ids = [cid for cid, _ in await h.services.questions.categories()]
    labels = suggested(out)
    assert len(labels) == len(category_ids) + 1
    for category_id, label in zip(category_ids, labels[:-1], strict=True):
        await h.send(T.TEXT_COMMANDS["menu"])
        await h.send(T.TEXT_COMMANDS["learn"])
        question_out = await h.send(label)
        assert f"{T.CATEGORY_NAMES[category_id]} · pytanie 1" in all_text(question_out), label


def test_facebook_question_image_sent_as_attachment():
    question = make_question(media={"url": "https://example.com/znak-a7.png", "altText": "Znak A-7"})
    activity = _adapt(builders.question_card(question, "Nagłówek"), "facebook")
    [image] = activity.attachments
    assert image.content_url == "https://example.com/znak-a7.png" and image.content_type == "image/png"


def test_facebook_progress_facts_as_lines():
    from services.progress_service import compute_stats

    attempts = [
        {"kind": "answer", "questionId": "Q1", "category": "znaki", "correct": True, "ts": "1"},
        {"kind": "answer", "questionId": "Q2", "category": "znaki", "correct": False, "ts": "2"},
    ]
    activity = _adapt(builders.progress_card(compute_stats(attempts), 74, 68), "facebook")
    assert "Znaki drogowe: 50% (1/2)" in activity.text


def test_facebook_plain_text_message_loses_markdown():
    activity = adapt_activity(MessageFactory.text("**Egzamin próbny**. Powodzenia!"), profile_for("facebook"))
    assert activity.text == "Egzamin próbny. Powodzenia!"


def test_webchat_plain_text_keeps_markdown():
    activity = adapt_activity(MessageFactory.text("**Egzamin**"), profile_for("webchat"))
    assert activity.text == "**Egzamin**"


# --- SMS: sam tekst z podpowiedzią ---


def test_sms_lists_options_in_text():
    activity = _adapt(builders.question_card(make_question(), "Nagłówek"), "sms")
    assert not activity.suggested_actions and not activity.attachments
    assert T.TEXT_OPTIONS_HINT.format(options="TAK / NIE") in activity.text


def test_too_many_buttons_for_quick_replies_go_to_hint():
    profile = ChannelProfile(adaptive_cards=False, max_suggested_actions=3)
    activity = adapt_activity(MessageFactory.attachment(builders.categories_card(CATEGORIES)), profile)
    assert not activity.suggested_actions
    assert T.CATEGORY_NAMES["znaki"] in activity.text and T.TEXT_OPTIONS_HINT.split("{")[0] in activity.text


# --- Tekst wysyłany przez przyciski ---


def test_button_commands_are_understood_by_bot():
    assert button_command({"answer": "TAK", "qid": "Q1"}) == "TAK"
    assert button_command({"category": "znaki"}) == "Znaki drogowe"
    assert button_command({"action": "next", "qid": "Q1"}) == T.TEXT_COMMANDS["next"]
    # „Zadaj kolejne pytanie”: w kanale tekstowym po prostu pisze się następne pytanie.
    assert button_command({"action": "ask"}) is None


# --- Całe rozmowy w kanale tekstowym (Facebook) ---


async def test_facebook_learning_flow_by_quick_replies():
    h = BotHarness(channel_id="facebook")
    out = await h.join()
    assert "Cześć! Jestem PrawkoBot" in all_text(out)
    assert T.TEXT_COMMANDS["learn"] in suggested(out)
    out = await h.send(T.TEXT_COMMANDS["learn"])
    assert T.CHOOSE_CATEGORY_TITLE in all_text(out)
    out = await h.send(T.CATEGORY_NAMES["znaki"])
    assert suggested(out) == ["TAK", "NIE"] or suggested(out) == ["A", "B", "C"]
    question = next(q for q in await h.services.questions.all_questions() if q["text"] in all_text(out))
    out = await h.send(question["correct"])
    assert T.ANSWER_CORRECT in all_text(out)
    assert suggested(out) == [T.TEXT_COMMANDS["next"], T.TEXT_COMMANDS["menu"]]
    out = await h.send(T.TEXT_COMMANDS["next"])
    assert "pytanie 2" in all_text(out)
    assert all(not activity.attachments for activity in out)


async def test_facebook_exam_abort_by_quick_replies():
    h = BotHarness(channel_id="facebook")
    await h.join()
    out = await h.send(T.TEXT_COMMANDS["exam"])
    assert "pytanie 1/32" in all_text(out)
    out = await h.send("przerwij")
    assert suggested(out) == ["tak", "nie"]
    out = await h.send("tak")
    assert "Egzamin przerwany" in all_text(out)


async def test_facebook_expert_answer_offers_menu_only():
    h = BotHarness(channel_id="facebook")
    await h.join()
    out = await h.send(T.TEXT_COMMANDS["expert"])
    assert "Zadaj pytanie" in all_text(out)
    out = await h.send("kto ma pierwszeństwo na rondzie?")
    assert suggested(out) == [T.TEXT_COMMANDS["menu"]]


# --- Teams: wybór działu z listy rozwijanej ---


async def test_teams_category_choice_set_starts_learning():
    h = BotHarness(channel_id="msteams")
    out = await h.join()
    out = await h.click(out, action="learn")
    card = last_card(out)
    assert any(block["type"] == "Input.ChoiceSet" for block in card["body"])
    choose = next(a["data"] for a in card["actions"] if a["title"] == T.BTN_CHOOSE)
    # Web Chat i Teams dołączają wartość listy do danych przycisku Action.Submit.
    out = await h.send(value={**choose, "category": "znaki"})
    question = await h.current_question(out)
    assert question["category"] == "znaki"


async def test_facebook_progress_quick_reply_practices_weakest_category():
    """Przycisk „Ćwicz: Pierwszeństwo przejazdu” jest w Messengerze skrócony do „Pierwszeństwo”
    i wysłany jako tekst, który z menu uruchamia naukę tego działu."""
    h = BotHarness(channel_id="facebook")
    await h.join()
    user = pseudonymize("facebook", h.user.id, h.services.user_id_salt)
    question = make_question("Q-P", category="pierwszenstwo")
    for _ in range(3):
        await h.services.progress.record_answer(user, question, "NIE", False, 1000, "learn")
    out = await h.send(T.TEXT_COMMANDS["progress"])
    assert "Pierwszeństwo" in suggested(out)
    out = await h.send("Pierwszeństwo")
    assert f"{T.CATEGORY_NAMES['pierwszenstwo']} · pytanie 1" in all_text(out)


async def test_facebook_report_question_by_quick_reply():
    from repositories.memory_repo import InMemoryReportRepository
    from services.rate_limit import RateLimiter
    from services.report_service import ReportService

    h = BotHarness(channel_id="facebook")
    repo = InMemoryReportRepository()
    h.services.reports = ReportService(repo, RateLimiter(10, 3600))
    await h.send(T.TEXT_COMMANDS["learn"])
    out = await h.send(T.CATEGORY_NAMES["znaki"])
    question = next(q for q in await h.services.questions.all_questions() if q["text"] in all_text(out))
    out = await h.send(question["correct"])
    assert suggested(out) == [T.TEXT_COMMANDS["next"], T.TEXT_COMMANDS["report"], T.TEXT_COMMANDS["menu"]]
    out = await h.send(T.TEXT_COMMANDS["report"])
    await h.send("literówka w treści")
    [report] = await repo.list_reports()
    assert report["questionId"] == question["id"]
