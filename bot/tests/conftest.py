"""Wspólne elementy testów PrawkoBot (dokument 03).

Testy działają bez sieci i bez Azure: pytania z data/questions.json, repozytoria w pamięci,
Bot Framework TestAdapter zamiast Bot Connector i atrapa klienta Azure OpenAI.
Testy „na żywo” z katalogu tests/live uruchamiają się tylko po ustawieniu RUN_LIVE_TESTS=1.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import List, Optional

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Testy offline nie mogą przypadkiem trafić w usługi skonfigurowane w pliku .env.
if os.environ.get("RUN_LIVE_TESTS") != "1":
    for _name in (
        "COSMOS_ENDPOINT",
        "COSMOS_KEY",
        "AZURE_OPENAI_ENDPOINT",
        "AZURE_OPENAI_API_KEY",
        "APPLICATIONINSIGHTS_CONNECTION_STRING",
        "MicrosoftAppId",
        "MicrosoftAppPassword",
        "MicrosoftAppTenantId",
        "DIRECT_LINE_SECRET",
    ):
        os.environ[_name] = ""

from botbuilder.core import ConversationState, MemoryStorage  # noqa: E402
from botbuilder.core.adapters import TestAdapter  # noqa: E402
from botbuilder.schema import Activity, ActivityTypes, ChannelAccount  # noqa: E402

from bot.prawko_bot import PrawkoBot  # noqa: E402
from config import BASE_DIR, DefaultConfig, ExamConfig  # noqa: E402
from dialogs.common import BotServices  # noqa: E402
from dialogs.main_dialog import MainDialog  # noqa: E402
from repositories.memory_repo import InMemoryProgressRepository, JsonQuestionRepository  # noqa: E402
from services.ai_service import AiService  # noqa: E402
from services.intent_service import IntentService  # noqa: E402
from services.progress_service import ProgressService  # noqa: E402
from services.question_service import QuestionService  # noqa: E402

QUESTIONS_FILE = BASE_DIR / "data" / "questions.json"


# --- Atrapa Azure OpenAI (ten sam kształt odpowiedzi co openai.AsyncAzureOpenAI) ---


class _Obj:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


def completion(text: Optional[str]):
    return _Obj(choices=[_Obj(message=_Obj(content=text))])


class FakeCompletions:
    """Odpowiada zależnie od promptu systemowego. mode: ok, fail (wyjątek), slow (przekroczenie
    limitu czasu), filter (błąd filtra treści), albo funkcja (system, user) -> str."""

    def __init__(self, mode="ok"):
        self.mode = mode
        self.calls: List[dict] = []

    async def create(self, model, messages, temperature, max_tokens):
        import asyncio

        self.calls.append({"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens})
        system, user = messages[0]["content"], messages[1]["content"]
        if callable(self.mode):
            return completion(self.mode(system, user))
        if self.mode == "fail":
            raise RuntimeError("Azure OpenAI niedostępne (atrapa)")
        if self.mode == "filter":
            raise RuntimeError("Error code: 400 - {'error': {'code': 'content_filter'}}")
        if self.mode == "slow":
            await asyncio.sleep(5)
        if "Klasyfikujesz" in system:
            return completion("none")
        if "pogod" in user.lower() or "przepis na" in user.lower():
            return completion("POZA_TEMATEM")
        return completion("To jest wyjaśnienie AI (test).")


class FakeOpenAIClient:
    def __init__(self, mode="ok"):
        self.chat = _Obj(completions=FakeCompletions(mode))

    @property
    def calls(self):
        return self.chat.completions.calls


# --- Fabryki danych ---


@pytest.fixture(scope="session")
def exam_config() -> ExamConfig:
    return ExamConfig.load(BASE_DIR / "exam_config.json")


@pytest.fixture(scope="session")
def sample_questions() -> List[dict]:
    with open(QUESTIONS_FILE, encoding="utf-8") as file:
        return json.load(file)


def make_question(qid="Q-T1", category="znaki", qtype="basic", points=3, correct=None, **extra) -> dict:
    if qtype == "basic":
        answers = {"TAK": "Tak", "NIE": "Nie"}
        correct = correct or "TAK"
    else:
        answers = {"A": "Odpowiedź A", "B": "Odpowiedź B", "C": "Odpowiedź C"}
        correct = correct or "A"
    question = {
        "id": qid,
        "category": category,
        "type": qtype,
        "points": points,
        "text": f"Treść pytania {qid}",
        "answers": answers,
        "correct": correct,
        "media": None,
        "legalBasis": "Art. 1 ustawy testowej",
        "staticExplanation": f"Statyczne wyjaśnienie {qid}.",
    }
    question.update(extra)
    return question


class ListQuestionRepository(JsonQuestionRepository):
    """Repozytorium pytań z listy w pamięci (bez pliku)."""

    def __init__(self, questions: List[dict]):
        self._questions = {q["id"]: q for q in questions}


# --- Rozmowa z botem przez TestAdapter ---


class BotHarness:
    """Cały bot (PrawkoBot + MainDialog) na TestAdapter. send() zwraca aktywności wysłane w turze."""

    def __init__(self, ai_mode=None, user_id="user1", channel_id=None):
        self.channel_id = channel_id  # np. "facebook", "msteams"; None = kanał testowy TestAdapter
        cfg = DefaultConfig()
        ai = AiService(client=FakeOpenAIClient(ai_mode), timeout_seconds=0.5) if ai_mode else AiService()
        self.ai = ai
        self.progress_repo = InMemoryProgressRepository()
        self.services = BotServices(
            questions=QuestionService(JsonQuestionRepository(cfg.QUESTIONS_FILE), cfg.EXAM),
            progress=ProgressService(self.progress_repo),
            ai=ai,
            intents=IntentService(ai),
            exam=cfg.EXAM,
            user_id_salt="test-salt",
        )
        self.state = ConversationState(MemoryStorage())
        self.bot = PrawkoBot(self.state, MainDialog(self.services))
        self.adapter = TestAdapter(self.bot.on_turn)
        self.user = ChannelAccount(id=user_id, name="Kursant")

    async def _receive(self, activity: Activity) -> List[Activity]:
        activity.from_property = self.user
        if self.channel_id:
            activity.channel_id = self.channel_id
        await self.adapter.receive_activity(activity)
        out = list(self.adapter.activity_buffer)
        self.adapter.activity_buffer.clear()
        return out

    async def send(self, text: Optional[str] = None, value: Optional[dict] = None) -> List[Activity]:
        return await self._receive(Activity(type=ActivityTypes.message, text=text, value=value))

    async def join(self) -> List[Activity]:
        return await self._receive(
            Activity(type=ActivityTypes.conversation_update, members_added=[ChannelAccount(id=self.user.id)])
        )

    async def event(self, name: str) -> List[Activity]:
        return await self._receive(Activity(type=ActivityTypes.event, name=name))

    async def current_question(self, out: List[Activity]) -> dict:
        return await self.services.questions.get(card_qid(last_card(out)))

    async def answer(self, out: List[Activity], correct: bool = True):
        """Klika przycisk odpowiedzi na ostatniej karcie z pytaniem."""
        card = last_card(out)
        question = await self.services.questions.get(card_qid(card))
        letter = question["correct"] if correct else next(k for k in question["answers"] if k != question["correct"])
        return await self.click(out, answer=letter), question

    async def click(self, out: List[Activity], **match) -> List[Activity]:
        """Klika przycisk z ostatniej karty, którego dane zawierają podane pola (z cid, jak w Web Chat)."""
        data = button_data(last_card(out), **match)
        return await self.send(value=data)


def last_card(out: List[Activity]) -> Optional[dict]:
    for activity in reversed(out):
        if activity.attachments:
            return activity.attachments[0].content
    return None


def card_text(out: List[Activity]) -> str:
    """Cała treść tury (teksty i karty) jako jeden napis do asercji."""
    parts = []
    for activity in out:
        if activity.text:
            parts.append(activity.text)
        for attachment in activity.attachments or []:
            parts.append(json.dumps(attachment.content, ensure_ascii=False))
    return "\n".join(parts)


def suggested(out: List[Activity]) -> List[str]:
    """Wartości szybkich odpowiedzi (suggested actions) z ostatniej wiadomości, która je ma."""
    for activity in reversed(out):
        if activity.suggested_actions and activity.suggested_actions.actions:
            return [action.value for action in activity.suggested_actions.actions]
    return []


def all_text(out: List[Activity]) -> str:
    """Same teksty wiadomości (bez załączników): to, co widzi użytkownik kanału tekstowego."""
    return "\n".join(activity.text for activity in out if activity.text)


def card_qid(card: dict) -> Optional[str]:
    for action in card.get("actions", []):
        if "qid" in action.get("data", {}):
            return action["data"]["qid"]
    return None


def button_data(card: dict, **match) -> dict:
    for action in card.get("actions", []):
        data = action.get("data", {})
        if all(data.get(k) == v for k, v in match.items()):
            return data
    raise AssertionError(f"Brak przycisku {match} na karcie: {[a.get('data') for a in card.get('actions', [])]}")


def button_titles(card: dict) -> List[str]:
    return [a["title"] for a in card.get("actions", [])]


@pytest.fixture
def harness() -> BotHarness:
    return BotHarness()
