"""Menu główne i polecenia globalne (FR-01, FR-11, FR-12).

MainDialog jest korzeniem rozmowy: pokazuje menu, rozpoznaje intencję z przycisku lub tekstu,
uruchamia dialog trybu, a po jego zakończeniu wraca do menu. Przed każdym krokiem dialogu
podrzędnego przechwytuje polecenia „pomoc”, „menu” i „anuluj”.
"""

from __future__ import annotations

from botbuilder.dialogs import (
    ComponentDialog,
    DialogContext,
    DialogTurnResult,
    DialogTurnStatus,
    WaterfallDialog,
    WaterfallStepContext,
)
from botbuilder.dialogs.prompts import PromptOptions, TextPrompt

from cards import builders
from dialogs.common import BotServices, card_message, match_category, submit_value, user_id
from dialogs.exam_dialog import ExamDialog
from dialogs.expert_dialog import ExpertDialog
from dialogs.learn_dialog import LearnDialog
from dialogs.reset_dialog import ResetDialog
from dialogs.review_dialog import ReviewDialog
from resources import texts_pl as T
from services import intent_service as intents
from services.intent_service import global_command

LOOP = "MainDialog.loop"
MENU_PROMPT = "MenuPrompt"

# Przyciski trybów, które kliknięte w starszej karcie przełączają tryb w trakcie innego dialogu.
_SWITCH_ACTIONS = {intents.LEARN, intents.EXAM, intents.REVIEW, intents.EXPERT, intents.PROGRESS, intents.RESET}


class MainDialog(ComponentDialog):
    def __init__(self, services: BotServices):
        super().__init__(MainDialog.__name__)
        self.services = services
        self.add_dialog(TextPrompt(MENU_PROMPT))
        self.add_dialog(LearnDialog(services))
        self.add_dialog(ReviewDialog(services))
        self.add_dialog(ExamDialog(services))
        self.add_dialog(ExpertDialog(services))
        self.add_dialog(ResetDialog(services))
        self.add_dialog(WaterfallDialog(LOOP, [self.menu_step, self.dispatch_step, self.loop_step]))
        self.initial_dialog_id = LOOP

    async def on_continue_dialog(self, inner_dc: DialogContext) -> DialogTurnResult:
        context = inner_dc.context
        command = global_command(context.activity.text)
        active = inner_dc.active_dialog.id if inner_dc.active_dialog else None
        in_exam = active == ExamDialog.__name__

        if command == intents.HELP:
            await context.send_activity(T.HELP_TEXT)
            if in_exam:
                await context.send_activity(T.HELP_DURING_EXAM)
            # Bieżący prompt dalej czeka na odpowiedź.
            return DialogTurnResult(DialogTurnStatus.Waiting)

        if command in (intents.MENU, intents.CANCEL) and not in_exam:
            in_child = active not in (None, MENU_PROMPT)
            await inner_dc.cancel_all_dialogs()
            if in_child and command == intents.CANCEL:
                await context.send_activity(T.CANCELLED)
            return await inner_dc.begin_dialog(LOOP)

        action = submit_value(context).get("action")
        if action in _SWITCH_ACTIONS and active not in (None, MENU_PROMPT) and not in_exam:
            await inner_dc.cancel_all_dialogs()
            return await inner_dc.begin_dialog(LOOP, {"initial_text": action})

        return await super().on_continue_dialog(inner_dc)

    async def menu_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        options = step.options or {}
        initial_text = options.get("initial_text")
        if initial_text:
            # Pierwsza wiadomość rozmowy albo przełączenie trybu: od razu rozpoznaj intencję.
            intent = await self._recognize(step, initial_text)
            if intent not in (intents.NONE, intents.MENU, intents.CANCEL):
                return await step.next({"intent": intent, "text": initial_text})
            prompt = card_message(builders.welcome_card())
        elif options.get("menu_shown"):
            prompt = None  # karta z przyciskami menu jest już widoczna
        else:
            prompt = card_message(builders.menu_card())
        return await step.prompt(MENU_PROMPT, PromptOptions(prompt=prompt))

    async def dispatch_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        if isinstance(step.result, dict):
            intent, text = step.result["intent"], step.result["text"]
        else:
            text = step.result
            intent = await self._recognize(step, text)
        value = submit_value(step.context)

        if intent == intents.LEARN:
            category = value.get("category") or await self._typed_category(text)
            return await step.begin_dialog(LearnDialog.__name__, {"category": category})
        if intent == intents.EXAM:
            return await step.begin_dialog(ExamDialog.__name__)
        if intent == intents.REVIEW:
            return await step.begin_dialog(ReviewDialog.__name__)
        if intent == intents.RESET:
            return await step.begin_dialog(ResetDialog.__name__)
        if intent == intents.EXPERT:
            # Pytanie wpisane z menu (np. „kto ma pierwszeństwo na rondzie?”) trafia od razu do eksperta.
            is_free_text = not value and intents.rule_intent(text) != intents.EXPERT
            return await step.begin_dialog(ExpertDialog.__name__, {"question": text if is_free_text else None})
        if intent == intents.PROGRESS:
            uid = user_id(step.context, self.services.user_id_salt)
            stats = await self.services.progress.stats(uid)
            daily = await self.services.progress.daily(uid)
            cfg = self.services.exam
            await step.context.send_activity(
                card_message(builders.progress_card(stats, cfg.max_score, cfg.pass_threshold, daily))
            )
            return await step.replace_dialog(LOOP, {"menu_shown": True})
        if intent == intents.HELP:
            await step.context.send_activity(T.HELP_TEXT)
            return await step.replace_dialog(LOOP)
        if intent in (intents.MENU, intents.CANCEL):
            return await step.replace_dialog(LOOP)
        await step.context.send_activity(T.NOT_UNDERSTOOD)
        return await step.replace_dialog(LOOP)

    async def loop_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        result = step.result if isinstance(step.result, dict) else {}
        return await step.replace_dialog(LOOP, {"menu_shown": bool(result.get("menu_shown"))})

    async def _recognize(self, step: WaterfallStepContext, text: str) -> str:
        value = submit_value(step.context)
        if value.get("category") or await self._typed_category(text):
            return intents.LEARN
        return await self.services.intents.recognize(text)

    async def _typed_category(self, text: str):
        """Nazwa działu wpisana w menu (albo wysłana szybką odpowiedzią z karty postępów) od razu
        uruchamia naukę tego działu."""
        categories = [category for category, _ in await self.services.questions.categories()]
        return match_category(text, categories)
