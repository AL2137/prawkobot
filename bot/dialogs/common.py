"""Elementy wspólne dialogów: kontener serwisów, walidatory promptów i pomocnicze funkcje."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional

from botbuilder.core import MessageFactory, TurnContext
from botbuilder.dialogs.prompts import PromptValidatorContext
from botbuilder.schema import Activity, ActivityTypes

from config import ExamConfig
from resources import texts_pl as T
from services.ai_service import AiService
from services.intent_service import CANCEL, MENU, IntentService, global_command, normalize
from services.progress_service import DailyProgress, ProgressService, pseudonymize
from services.question_service import QuestionService
from services.rate_limit import RateLimiter
from services.report_service import ReportService
from services.scoring_service import normalize_answer

# Identyfikatory promptów współdzielone przez dialogi.
ANSWER_PROMPT = "AnswerPrompt"
NEXT_PROMPT = "NextPrompt"
YES_NO_PROMPT = "YesNoPrompt"
FREE_TEXT_PROMPT = "FreeTextPrompt"

_NEXT_WORDS = {"dalej", "next", "nastepne", "nastepne pytanie", "kontynuuj", "continue", "ok", "tak", "jeszcze"}
_YES_WORDS = {"tak", "t", "yes", "y", "potwierdzam", "jasne", "oczywiscie"}
_NO_WORDS = {"nie", "n", "no", "anuluj", "rezygnuje"}
_REPORT_WORDS = {"zglos blad", "zglos", "zgloszenie", "blad w pytaniu", "zglos blad w pytaniu"}


@dataclass
class BotServices:
    questions: QuestionService
    progress: ProgressService
    ai: AiService
    intents: IntentService
    exam: ExamConfig
    user_id_salt: str
    # Limit pytań do eksperta na użytkownika (Z-2); None = bez limitu.
    expert_limiter: Optional[RateLimiter] = None
    # Zgłoszenia błędów w pytaniach; None = bez przycisku „Zgłoś błąd”.
    reports: Optional[ReportService] = None


def submit_value(context: TurnContext) -> dict:
    """Dane z przycisku Adaptive Card (Action.Submit) albo pusty słownik dla zwykłego tekstu."""
    value = context.activity.value
    return value if isinstance(value, dict) else {}


def match_category(text: Optional[str], categories: Iterable[str]) -> Optional[str]:
    """Dział wpisany tekstem: identyfikator, pełna nazwa albo jej początek (min. 4 znaki, np.
    „Pierwszeństwo” ze skróconej szybkiej odpowiedzi Messengera). Wielkość liter i ogonki bez znaczenia."""
    typed = normalize(text)
    if not typed:
        return None
    for category in categories:
        name = normalize(T.category_name(category))
        if typed in (normalize(category), name) or (len(typed) >= 4 and name.startswith(typed)):
            return category
    return None


def user_id(context: TurnContext, salt: str) -> str:
    sender = context.activity.from_property
    return pseudonymize(context.activity.channel_id or "", sender.id if sender else "anon", salt)


async def send_typing(context: TurnContext) -> None:
    """Wskaźnik pisania przed dłuższym wywołaniem AI (NFR-02)."""
    await context.send_activity(Activity(type=ActivityTypes.typing))


async def send_daily_goal(context: TurnContext, daily: DailyProgress) -> None:
    """Gratulacje po osiągnięciu celu dziennego (tylko przy odpowiedzi, która go przekroczyła)."""
    if daily.goal_just_reached:
        await context.send_activity(T.DAILY_GOAL_REACHED.format(goal=daily.goal, streak=daily.streak))


def card_message(attachment) -> Activity:
    return MessageFactory.attachment(attachment)


async def answer_validator(prompt_context: PromptValidatorContext) -> bool:
    """Przyjmuje TAK/NIE lub A/B/C dla bieżącego pytania. Opcja allow_cancel przepuszcza
    polecenia przerwania, które obsługuje dialog egzaminu (UC2, scenariusz 4b)."""
    validations = prompt_context.options.validations or {}
    context = prompt_context.context
    value = submit_value(context)
    if value.get("qid") and value["qid"] != validations.get("qid"):
        await context.send_activity(T.STALE_CARD)
        return False
    text = prompt_context.recognized.value if prompt_context.recognized.succeeded else None
    if validations.get("allow_cancel") and global_command(text) in (CANCEL, MENU):
        return True
    if normalize_answer(text) in validations.get("allowed", ()):
        return True
    await context.send_activity(
        T.CHOOSE_ANSWER_BASIC if validations.get("type") == "basic" else T.CHOOSE_ANSWER_SPECIALIST
    )
    return False


def wants_report(context: TurnContext, text: Optional[str]) -> bool:
    """Przycisk „Zgłoś błąd” albo wpisane „zgłoś błąd” (także szybka odpowiedź w Messengerze)."""
    return submit_value(context).get("action") == "report" or normalize(text) in _REPORT_WORDS


async def next_validator(prompt_context: PromptValidatorContext) -> bool:
    """Przycisk „Dalej” / „Kontynuuj” albo wpisane „dalej”. Z validations["report"] przyjmuje też
    „Zgłoś błąd”, które dialog obsługuje w następnym kroku."""
    validations = prompt_context.options.validations or {}
    context = prompt_context.context
    value = submit_value(context)
    if value.get("qid") and validations.get("qid") and value["qid"] != validations["qid"]:
        await context.send_activity(T.STALE_CARD)
        return False
    if value.get("action") in ("next", "continue", "mistakes"):
        return True
    text = prompt_context.recognized.value if prompt_context.recognized.succeeded else ""
    if validations.get("report") and wants_report(context, text):
        return True
    if normalize(text) in _NEXT_WORDS | set(validations.get("extra_words", ())):
        return True
    await context.send_activity(validations.get("hint", T.CHOOSE_NEXT))
    return False


def yes_no(text: Optional[str]) -> Optional[bool]:
    normalized = normalize(text)
    if normalized in _YES_WORDS:
        return True
    if normalized in _NO_WORDS:
        return False
    return None


async def yes_no_validator(prompt_context: PromptValidatorContext) -> bool:
    text = prompt_context.recognized.value if prompt_context.recognized.succeeded else None
    if yes_no(text) is not None:
        return True
    await prompt_context.context.send_activity(T.YES_NO_RETRY)
    return False


async def free_text_validator(prompt_context: PromptValidatorContext) -> bool:
    return prompt_context.recognized.succeeded and bool((prompt_context.recognized.value or "").strip())
