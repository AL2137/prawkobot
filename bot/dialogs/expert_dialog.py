"""„Zapytaj eksperta” (FR-10, FR-13, US-05): swobodne pytania o przepisy.

Odpowiedź AI opiera się na pytaniach z bazy dobranych wyszukiwaniem słów kluczowych
(prosty RAG; Azure AI Search jest opcjonalnym rozszerzeniem z rozdz. 4.2). Bez AI bot
pokazuje pasujące wyjaśnienia z bazy (NFR-17).
"""

from __future__ import annotations

import math

from botbuilder.core import MessageFactory
from botbuilder.dialogs import ComponentDialog, DialogTurnResult, WaterfallDialog, WaterfallStepContext
from botbuilder.dialogs.prompts import PromptOptions, TextPrompt

from cards import builders
from dialogs.common import (
    FREE_TEXT_PROMPT,
    BotServices,
    card_message,
    free_text_validator,
    send_typing,
    submit_value,
    user_id,
)
from resources import texts_pl as T
from services import telemetry

LOOP = "ExpertDialog.loop"
ASK_AGAIN = "ask"


class ExpertDialog(ComponentDialog):
    def __init__(self, services: BotServices):
        super().__init__(ExpertDialog.__name__)
        self.services = services
        self.add_dialog(TextPrompt(FREE_TEXT_PROMPT, free_text_validator))
        self.add_dialog(WaterfallDialog(LOOP, [self.ask_step, self.answer_step, self.next_step]))
        self.initial_dialog_id = LOOP

    async def ask_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        question = (step.options or {}).get("question")
        if question:
            return await step.next(question)
        return await step.prompt(FREE_TEXT_PROMPT, PromptOptions(prompt=MessageFactory.text(T.EXPERT_PROMPT)))

    async def answer_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        text = (step.result or "").strip()
        if submit_value(step.context).get("action") == ASK_AGAIN:
            return await step.replace_dialog(LOOP, {})
        limit = self.services.ai.max_input_chars
        if len(text) > limit:
            await step.context.send_activity(T.EXPERT_TOO_LONG.format(limit=limit))
            return await step.replace_dialog(LOOP, {})
        if not await self._within_limit(step):
            return await step.prompt(FREE_TEXT_PROMPT, PromptOptions())
        await send_typing(step.context)
        related = await self.services.questions.search(text, limit=3)
        answer = await self.services.ai.answer_expert(text, related)
        telemetry.track_event(
            "ExpertQuestion",
            {"source": answer.source, "offTopic": answer.off_topic, "related": len(answer.related)},
        )
        if answer.off_topic:
            await step.context.send_activity(card_message(builders.expert_answer_card(T.EXPERT_OFF_TOPIC)))
        elif answer.text:
            await step.context.send_activity(
                card_message(builders.expert_answer_card(answer.text, T.EXPERT_DISCLAIMER))
            )
        elif answer.related:
            await step.context.send_activity(card_message(builders.expert_static_card(answer.related)))
        else:
            await step.context.send_activity(card_message(builders.expert_answer_card(T.EXPERT_NO_AI_NOTHING)))
        # Czekamy na kolejne pytanie: wpisany tekst jest od razu traktowany jako nowe pytanie.
        return await step.prompt(FREE_TEXT_PROMPT, PromptOptions())

    async def _within_limit(self, step: WaterfallStepContext) -> bool:
        """Limit pytań na użytkownika (Z-2). Bez Azure OpenAI pytania nic nie kosztują, więc nie ma limitu."""
        limiter = self.services.expert_limiter
        if limiter is None or not self.services.ai.available:
            return True
        key = user_id(step.context, self.services.user_id_salt)
        if limiter.hit(key):
            return True
        minutes = max(1, math.ceil(limiter.retry_after(key) / 60))
        telemetry.track_event("ExpertRateLimited", {})
        text = T.EXPERT_RATE_LIMITED.format(limit=limiter.limit, minutes=minutes)
        await step.context.send_activity(card_message(builders.expert_answer_card(text)))
        return False

    async def next_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        if submit_value(step.context).get("action") == ASK_AGAIN:
            return await step.replace_dialog(LOOP, {})
        return await step.replace_dialog(LOOP, {"question": step.result})
