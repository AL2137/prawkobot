"""Rozpoznawanie intencji z tekstu (FR-11) i polecenia globalne (FR-12)."""

import pytest
from conftest import FakeOpenAIClient

from services import intent_service as I
from services.ai_service import AiService
from services.intent_service import IntentService, global_command, rule_intent


@pytest.mark.parametrize(
    "text, command",
    [
        ("pomoc", I.HELP),
        ("Pomoc!", I.HELP),
        ("menu", I.MENU),
        ("Menu główne", I.MENU),
        ("anuluj", I.CANCEL),
        ("PRZERWIJ", I.CANCEL),
        ("stop", I.CANCEL),
        ("co oznacza znak stop?", None),
        ("pomoc przy wypadku", None),
    ],
)
def test_global_commands_only_as_whole_message(text, command):
    assert global_command(text) == command


@pytest.mark.parametrize(
    "text, intent",
    [
        ("chcę zrobić egzamin", I.EXAM),
        ("symulacja egzaminu", I.EXAM),
        ("pokaż wyniki", I.PROGRESS),
        ("moje postępy", I.PROGRESS),
        ("jak mi idzie", I.PROGRESS),
        ("powtórka", I.REVIEW),
        ("moje błędy", I.REVIEW),
        ("chcę się uczyć", I.LEARN),
        ("nauka tematyczna", I.LEARN),
        ("wyczyść postępy", I.RESET),
        ("usuń moje dane", I.RESET),
        ("zapytaj eksperta", I.EXPERT),
        ("co potrafisz", I.HELP),
        ("exam", I.EXAM),  # dane z przycisku action=exam
        ("ask", I.EXPERT),
        ("banan", None),
        ("Ile pytań jest na egzaminie?", None),  # pytanie merytoryczne, nie wybór trybu
    ],
)
def test_rule_intents(text, intent):
    assert rule_intent(text) == intent


async def test_question_without_rule_goes_to_expert():
    service = IntentService(AiService())
    assert await service.recognize("Ile pytań jest na egzaminie?") == I.EXPERT
    assert await service.recognize("Czy na autostradzie można zawracać") == I.EXPERT
    assert await service.recognize("banan") == I.NONE
    assert await service.recognize("") == I.NONE


async def test_ai_classification_used_only_when_rules_fail():
    client = FakeOpenAIClient(lambda system, user: "progress")
    service = IntentService(AiService(client=client))
    assert await service.recognize("egzamin") == I.EXAM
    assert client.calls == []  # reguła wystarczyła, bez kosztu wywołania modelu
    assert await service.recognize("no hej") == I.PROGRESS
    assert len(client.calls) == 1


async def test_ai_classification_unknown_label_is_ignored():
    service = IntentService(AiService(client=FakeOpenAIClient(lambda s, u: "zamów pizzę")))
    assert await service.recognize("hmm") == I.NONE
