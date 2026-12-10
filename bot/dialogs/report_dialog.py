"""Zgłoszenie błędu w pytaniu: przycisk „Zgłoś błąd” na karcie z wyjaśnieniem (nauka, powtórka,
przegląd błędów po egzaminie). Dialog pyta o krótki opis, zapisuje zgłoszenie i kończy się,
a dialog nadrzędny przechodzi do kolejnego pytania.

Opcje: qid (zgłaszane pytanie) i mode (learn, review, exam).
"""

from __future__ import annotations

from botbuilder.core import MessageFactory
from botbuilder.dialogs import ComponentDialog, DialogTurnResult, WaterfallDialog, WaterfallStepContext
from botbuilder.dialogs.prompts import PromptOptions, TextPrompt

from dialogs.common import FREE_TEXT_PROMPT, BotServices, free_text_validator, user_id
from resources import texts_pl as T


class ReportDialog(ComponentDialog):
    def __init__(self, services: BotServices):
        super().__init__(ReportDialog.__name__)
        self.services = services
        self.add_dialog(TextPrompt(FREE_TEXT_PROMPT, free_text_validator))
        self.add_dialog(WaterfallDialog(f"{self.id}.steps", [self.ask_step, self.save_step]))
        self.initial_dialog_id = f"{self.id}.steps"

    async def ask_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        reports = self.services.reports
        uid = user_id(step.context, self.services.user_id_salt)
        if not reports.allowed(uid):
            await step.context.send_activity(T.REPORT_LIMITED.format(minutes=reports.retry_minutes(uid)))
            return await step.end_dialog()
        return await step.prompt(FREE_TEXT_PROMPT, PromptOptions(prompt=MessageFactory.text(T.REPORT_ASK)))

    async def save_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        options = step.options or {}
        question = await self.services.questions.get(options.get("qid"))
        if question is not None:
            await self.services.reports.report(question, step.result, options.get("mode", ""))
        await step.context.send_activity(T.REPORT_THANKS)
        return await step.end_dialog()
