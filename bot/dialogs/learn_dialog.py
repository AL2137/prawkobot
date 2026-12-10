"""Nauka tematyczna (FR-02, FR-03, FR-04, FR-07, US-01, US-02).

Jedna iteracja dialogu to jedno pytanie: karta pytania, odpowiedź, karta z wyjaśnieniem
i „Dalej”. Stan serii (dział, zadane pytania, wynik) jest przekazywany w opcjach
replace_dialog, więc trafia do stanu rozmowy w Cosmos DB i przetrwa restart aplikacji (ADR-04).
"""

from __future__ import annotations

import time

from botbuilder.dialogs import ComponentDialog, DialogTurnResult, WaterfallDialog, WaterfallStepContext
from botbuilder.dialogs.prompts import PromptOptions, PromptValidatorContext, TextPrompt

from cards import builders
from dialogs.common import (
    ANSWER_PROMPT,
    NEXT_PROMPT,
    BotServices,
    answer_validator,
    card_message,
    match_category,
    next_validator,
    send_daily_goal,
    send_typing,
    submit_value,
    user_id,
    wants_report,
)
from dialogs.report_dialog import ReportDialog
from resources import texts_pl as T
from services.question_service import allowed_answers
from services.scoring_service import normalize_answer

CATEGORY_PROMPT = "CategoryPrompt"
CONTINUE_PROMPT = "ContinuePrompt"


class LearnDialog(ComponentDialog):
    MODE = "learn"

    def __init__(self, services: BotServices, dialog_id: str = None):
        super().__init__(dialog_id or LearnDialog.__name__)
        self.services = services
        self._loop_id = f"{self.id}.loop"
        self.add_dialog(TextPrompt(CATEGORY_PROMPT, self._category_validator))
        self.add_dialog(TextPrompt(ANSWER_PROMPT, answer_validator))
        self.add_dialog(TextPrompt(NEXT_PROMPT, next_validator))
        self.add_dialog(TextPrompt(CONTINUE_PROMPT, next_validator))
        self.add_dialog(ReportDialog(services))
        self.add_dialog(
            WaterfallDialog(
                self._loop_id,
                [
                    self.prepare_step,
                    self.question_step,
                    self.answer_step,
                    self.report_step,
                    self.after_feedback_step,
                    self.loop_step,
                ],
            )
        )
        self.initial_dialog_id = self._loop_id

    # --- Kroki ---

    async def prepare_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        state = dict(step.options or {})
        state.setdefault("asked", [])
        state.setdefault("count", 0)
        state.setdefault("correct", 0)
        step.values["state"] = state
        if state.get("category"):
            return await step.next(None)
        categories = await self.services.questions.categories()
        return await step.prompt(
            CATEGORY_PROMPT,
            PromptOptions(
                prompt=card_message(builders.categories_card(categories)),
                validations={"categories": [cid for cid, _ in categories]},
            ),
        )

    async def question_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        state = step.values["state"]
        if step.result:
            state["category"] = step.result
        question = await self._next_question(step, state)
        if question is None:
            return await step.end_dialog()
        state["current"] = question["id"]
        step.values["shown_at"] = time.time()
        header = self._header(question, state)
        return await step.prompt(
            ANSWER_PROMPT,
            PromptOptions(
                prompt=card_message(builders.question_card(question, header)),
                validations={
                    "qid": question["id"],
                    "allowed": list(allowed_answers(question)),
                    "type": question["type"],
                },
            ),
        )

    async def answer_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        state = step.values["state"]
        question = await self.services.questions.get(state["current"])
        given = normalize_answer(step.result)
        correct = given == question["correct"]
        elapsed_ms = int((time.time() - step.values["shown_at"]) * 1000)
        step.values["was_correct"] = correct
        daily = await self.services.progress.record_answer(
            user_id(step.context, self.services.user_id_salt), question, given, correct, elapsed_ms, self.MODE
        )
        await send_daily_goal(step.context, daily)
        await send_typing(step.context)
        explanation = await self.services.ai.explain(question, given)
        reportable = self.services.reports is not None
        card = builders.feedback_card(question, given, explanation.text, explanation.source, reportable)
        return await step.prompt(
            NEXT_PROMPT,
            PromptOptions(prompt=card_message(card), validations={"qid": question["id"], "report": reportable}),
        )

    async def report_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        """„Zgłoś błąd” zamiast „Dalej”: po zgłoszeniu seria idzie dalej jak po „Dalej”."""
        if self.services.reports is not None and wants_report(step.context, step.result):
            qid = step.values["state"]["current"]
            return await step.begin_dialog(ReportDialog.__name__, {"qid": qid, "mode": self.MODE})
        return await step.next(step.result)

    async def after_feedback_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        state = step.values["state"]
        state["asked"].append(state.pop("current"))
        state["count"] += 1
        state["correct"] += 1 if step.values.get("was_correct") else 0
        if self._series_finished(state):
            return await self._finish(step, state)
        batch = self.services.exam.learn_batch_size
        if state["count"] % batch == 0:
            done = state["correct"] - state.get("batch_offset", 0)
            state["batch_offset"] = state["correct"]
            return await step.prompt(
                CONTINUE_PROMPT,
                PromptOptions(
                    prompt=card_message(
                        builders.continue_card(
                            T.LEARN_BATCH_DONE_TITLE, T.LEARN_BATCH_DONE_TEXT.format(correct=done, total=batch)
                        )
                    )
                ),
            )
        return await step.next(None)

    async def loop_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        return await step.replace_dialog(self._loop_id, step.values["state"])

    # --- Punkty rozszerzeń dla powtórki (ReviewDialog) ---

    async def _next_question(self, step: WaterfallStepContext, state: dict):
        question, wrapped = await self.services.questions.next_learning_question(
            state["category"], exclude_ids=state["asked"]
        )
        if question is None:
            await step.context.send_activity(T.LEARN_NO_QUESTIONS)
            return None
        if wrapped:
            await step.context.send_activity(T.LEARN_ALL_ASKED)
            state["asked"] = []
        return question

    def _header(self, question: dict, state: dict) -> str:
        return T.LEARN_HEADER.format(category=T.category_name(question["category"]), n=state["count"] + 1)

    def _series_finished(self, state: dict) -> bool:
        return False

    async def _finish(self, step: WaterfallStepContext, state: dict) -> DialogTurnResult:
        return await step.end_dialog()

    # --- Walidacja wyboru działu ---

    @staticmethod
    async def _category_validator(prompt_context: PromptValidatorContext) -> bool:
        categories = prompt_context.options.validations["categories"]
        value = submit_value(prompt_context.context)
        chosen = value.get("category")
        if not chosen and prompt_context.recognized.succeeded:
            chosen = match_category(prompt_context.recognized.value, categories)
        if chosen in categories:
            prompt_context.recognized.value = chosen
            return True
        await prompt_context.context.send_activity(T.CATEGORY_UNKNOWN)
        return False
