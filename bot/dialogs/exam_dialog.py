"""Symulacja egzaminu teoretycznego (FR-05, FR-06, UC2, US-03).

Przebieg: losowanie 32 pytań wg exam_config, pytania jedno po drugim bez informacji
o poprawności i bez możliwości powrotu, limit czasu sprawdzany przy odpowiedzi, wynik
ZDANY/NIEZDANY i przegląd błędów z wyjaśnieniami. Cały stan egzaminu jest w opcjach
dialogu, a więc w stanie rozmowy (ADR-04).
"""

from __future__ import annotations

import time

from botbuilder.dialogs import (
    ComponentDialog,
    DialogContext,
    DialogTurnResult,
    WaterfallDialog,
    WaterfallStepContext,
)
from botbuilder.dialogs.prompts import PromptOptions, TextPrompt

from cards import builders
from dialogs.common import (
    ANSWER_PROMPT,
    NEXT_PROMPT,
    YES_NO_PROMPT,
    BotServices,
    answer_validator,
    card_message,
    next_validator,
    send_daily_goal,
    send_typing,
    user_id,
    wants_report,
    yes_no,
    yes_no_validator,
)
from dialogs.report_dialog import ReportDialog
from resources import texts_pl as T
from services import telemetry
from services.intent_service import CANCEL, MENU, global_command
from services.question_service import NotEnoughQuestionsError, allowed_answers
from services.scoring_service import (
    ExamAnswer,
    is_within_time,
    normalize_answer,
    score_exam,
    time_limit_seconds,
)

LOOP = "ExamDialog.loop"
SUMMARY = "ExamDialog.summary"
MISTAKES = "ExamDialog.mistakes"
SUMMARY_PROMPT = "ExamSummaryPrompt"

ABORT_REQUESTED = "__abort__"
ANSWERED = "__answered__"


class ExamDialog(ComponentDialog):
    def __init__(self, services: BotServices):
        super().__init__(ExamDialog.__name__)
        self.services = services
        self.add_dialog(TextPrompt(ANSWER_PROMPT, answer_validator))
        self.add_dialog(TextPrompt(YES_NO_PROMPT, yes_no_validator))
        self.add_dialog(TextPrompt(SUMMARY_PROMPT, next_validator))
        self.add_dialog(TextPrompt(NEXT_PROMPT, next_validator))
        self.add_dialog(WaterfallDialog(LOOP, [self.ask_step, self.answer_step, self.after_answer_step]))
        self.add_dialog(WaterfallDialog(SUMMARY, [self.summary_step, self.summary_choice_step]))
        self.add_dialog(ReportDialog(services))
        self.add_dialog(
            WaterfallDialog(MISTAKES, [self.mistake_step, self.mistake_report_step, self.mistake_next_step])
        )
        self.initial_dialog_id = LOOP

    async def on_continue_dialog(self, inner_dc: DialogContext) -> DialogTurnResult:
        # „menu”/„anuluj” podczas pytań obsługuje sam egzamin (prośba o potwierdzenie),
        # a po zakończeniu egzaminu (podsumowanie, przegląd błędów) po prostu go zamyka.
        command = global_command(inner_dc.context.activity.text)
        if command in (CANCEL, MENU) and inner_dc.stack and inner_dc.stack[-1].id != LOOP:
            return await inner_dc.cancel_all_dialogs()
        return await super().on_continue_dialog(inner_dc)

    # --- Pytania egzaminacyjne ---

    async def ask_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        state = dict(step.options or {})
        if "qids" not in state:
            try:
                questions = await self.services.questions.build_exam()
            except NotEnoughQuestionsError as error:
                await step.context.send_activity(T.EXAM_NOT_ENOUGH.format(details=error.describe()))
                return await step.end_dialog()
            cfg = self.services.exam
            await step.context.send_activity(
                T.EXAM_INTRO.format(
                    total=cfg.total_questions,
                    basic=cfg.basic.count,
                    specialist=cfg.specialist.count,
                    max_score=cfg.max_score,
                    threshold=cfg.pass_threshold,
                )
            )
            state = {"qids": [q["id"] for q in questions], "index": 0, "answers": {}}
        step.values["state"] = state
        question = await self.services.questions.get(state["qids"][state["index"]])
        # Po rezygnacji z przerwania pytanie wraca z czasem liczonym od pierwszego pokazania.
        step.values["shown_at"] = state.pop("shown_at", None) or time.time()
        header = T.EXAM_HEADER.format(n=state["index"] + 1, total=len(state["qids"]), points=question["points"])
        limit = T.EXAM_TIME_LIMIT.format(seconds=time_limit_seconds(question, self.services.exam))
        return await step.prompt(
            ANSWER_PROMPT,
            PromptOptions(
                prompt=card_message(builders.question_card(question, header, extra=[limit])),
                validations={
                    "qid": question["id"],
                    "allowed": list(allowed_answers(question)),
                    "type": question["type"],
                    "allow_cancel": True,
                },
            ),
        )

    async def answer_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        if global_command(step.result) in (CANCEL, MENU):
            # Na egzaminie nie ma pauzy: czas pytania biegnie także podczas pytania o przerwanie.
            step.values["state"]["shown_at"] = step.values["shown_at"]
            return await step.prompt(
                YES_NO_PROMPT, PromptOptions(prompt=card_message(builders.yes_no_card(T.EXAM_CONFIRM_ABORT)))
            )
        state = step.values["state"]
        question = await self.services.questions.get(state["qids"][state["index"]])
        elapsed_ms = int((time.time() - step.values["shown_at"]) * 1000)
        timed_out = not is_within_time(question, elapsed_ms, self.services.exam)
        state["answers"][question["id"]] = {
            "given": normalize_answer(step.result),
            "timeMs": elapsed_ms,
            "timedOut": timed_out,
        }
        if timed_out:
            await step.context.send_activity(T.EXAM_TIMEOUT_NOTE)
        state["index"] += 1
        return await step.next(ANSWERED)

    async def after_answer_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        state = step.values["state"]
        if step.result != ANSWERED:
            if yes_no(step.result):
                await step.context.send_activity(T.EXAM_ABORTED)
                telemetry.track_event("ExamAborted", {"answered": state["index"]})
                return await step.end_dialog()
            # Kontynuacja: to samo pytanie wraca, a jego czas liczy się dalej od pierwszego pokazania.
            await step.context.send_activity(T.EXAM_RESUMED)
            return await step.replace_dialog(LOOP, state)
        if state["index"] >= len(state["qids"]):
            return await step.replace_dialog(SUMMARY, state)
        return await step.replace_dialog(LOOP, state)

    # --- Wynik (FR-06) ---

    async def summary_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        state = dict(step.options)
        questions = await self.services.questions.get_many(state["qids"])
        answers = {
            qid: ExamAnswer(qid, a.get("given"), int(a.get("timeMs", 0)), bool(a.get("timedOut")))
            for qid, a in state["answers"].items()
        }
        result = score_exam(questions, answers, self.services.exam)
        daily = await self.services.progress.record_exam(
            user_id(step.context, self.services.user_id_salt), questions, answers, result
        )
        await send_daily_goal(step.context, daily)
        telemetry.track_event(
            "ExamFinished",
            {
                "score": result.score,
                "maxScore": result.max_score,
                "passed": result.passed,
                "wrong": result.wrong_count,
                "timedOut": len(result.timed_out_ids),
            },
        )
        state["wrong"] = result.wrong_ids
        step.values["state"] = state
        wrong_questions = await self.services.questions.get_many(result.wrong_ids)
        card = builders.exam_summary_card(result, wrong_questions)
        if not result.wrong_ids:
            await step.context.send_activity(card_message(card))
            return await step.end_dialog({"menu_shown": True})
        return await step.prompt(
            SUMMARY_PROMPT,
            PromptOptions(
                prompt=card_message(card),
                validations={"extra_words": ["bledy", "przejrzyj", "przejrzyj bledy", "pokaz bledy"]},
            ),
        )

    async def summary_choice_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        state = step.values["state"]
        state["mistake_index"] = 0
        return await step.replace_dialog(MISTAKES, state)

    # --- Przegląd błędów z wyjaśnieniami ---

    async def mistake_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        state = dict(step.options)
        step.values["state"] = state
        index = state["mistake_index"]
        question = await self.services.questions.get(state["wrong"][index])
        answer = state["answers"].get(question["id"], {})
        given = answer.get("given")
        timed_out = bool(answer.get("timedOut"))
        await send_typing(step.context)
        explanation = await self.services.ai.explain(question, None if timed_out else given)
        header = T.MISTAKE_HEADER.format(n=index + 1, total=len(state["wrong"]), points=question["points"])
        reportable = self.services.reports is not None
        card = builders.mistake_card(
            question, given, timed_out, explanation.text, explanation.source, header, reportable
        )
        return await step.prompt(
            NEXT_PROMPT,
            PromptOptions(prompt=card_message(card), validations={"qid": question["id"], "report": reportable}),
        )

    async def mistake_report_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        if self.services.reports is not None and wants_report(step.context, step.result):
            qid = step.values["state"]["wrong"][step.values["state"]["mistake_index"]]
            return await step.begin_dialog(ReportDialog.__name__, {"qid": qid, "mode": "exam"})
        return await step.next(step.result)

    async def mistake_next_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        state = step.values["state"]
        state["mistake_index"] += 1
        if state["mistake_index"] >= len(state["wrong"]):
            await step.context.send_activity(T.MISTAKES_DONE)
            return await step.end_dialog()
        return await step.replace_dialog(MISTAKES, state)
