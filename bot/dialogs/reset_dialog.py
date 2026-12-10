"""Usunięcie postępów użytkownika z potwierdzeniem (FR-15, NFR-08)."""

from __future__ import annotations

from botbuilder.dialogs import ComponentDialog, DialogTurnResult, WaterfallDialog, WaterfallStepContext
from botbuilder.dialogs.prompts import PromptOptions, TextPrompt

from cards import builders
from dialogs.common import YES_NO_PROMPT, BotServices, card_message, user_id, yes_no, yes_no_validator
from resources import texts_pl as T
from services import telemetry

LOOP = "ResetDialog.loop"


class ResetDialog(ComponentDialog):
    def __init__(self, services: BotServices):
        super().__init__(ResetDialog.__name__)
        self.services = services
        self.add_dialog(TextPrompt(YES_NO_PROMPT, yes_no_validator))
        self.add_dialog(WaterfallDialog(LOOP, [self.confirm_step, self.done_step]))
        self.initial_dialog_id = LOOP

    async def confirm_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        return await step.prompt(
            YES_NO_PROMPT, PromptOptions(prompt=card_message(builders.yes_no_card(T.RESET_CONFIRM)))
        )

    async def done_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        if yes_no(step.result):
            removed = await self.services.progress.reset(user_id(step.context, self.services.user_id_salt))
            telemetry.track_event("ProgressReset", {"documents": removed})
            await step.context.send_activity(T.RESET_DONE)
        else:
            await step.context.send_activity(T.RESET_KEPT)
        return await step.end_dialog()
