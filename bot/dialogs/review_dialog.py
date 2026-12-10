"""Powtórka słabych stron (FR-09): ta sama mechanika co nauka tematyczna, ale pytania
pochodzą z planu powtórek metodą Leitnera (ProgressService.review_plan)."""

from __future__ import annotations

from botbuilder.dialogs import DialogTurnResult, WaterfallStepContext

from dialogs.common import BotServices, user_id
from dialogs.learn_dialog import LearnDialog
from resources import texts_pl as T


class ReviewDialog(LearnDialog):
    MODE = "review"

    def __init__(self, services: BotServices):
        super().__init__(services, ReviewDialog.__name__)

    async def prepare_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        state = dict(step.options or {})
        if "queue" not in state:
            limit = self.services.exam.review_batch_size
            progress = self.services.progress
            plan = await progress.review_plan(user_id(step.context, self.services.user_id_salt), limit)
            # Pytania usunięte z bazy po udzieleniu odpowiedzi są pomijane.
            queue = [q["id"] for q in await self.services.questions.get_many(plan.question_ids)]
            if not queue:
                if plan.next_due is None:
                    await step.context.send_activity(T.REVIEW_EMPTY)
                else:
                    days = (plan.next_due - progress.today()).days
                    when = T.REVIEW_WHEN_TOMORROW if days <= 1 else T.REVIEW_WHEN_DAYS.format(days=days)
                    await step.context.send_activity(T.REVIEW_NOTHING_DUE.format(when=when))
                return await step.end_dialog()
            await step.context.send_activity(T.REVIEW_INTRO.format(count=len(queue)))
            state = {"queue": queue, "asked": [], "count": 0, "correct": 0, "category": "review"}
        step.values["state"] = state
        return await step.next(None)

    async def _next_question(self, step: WaterfallStepContext, state: dict):
        return await self.services.questions.get(state["queue"][state["count"]])

    def _header(self, question: dict, state: dict) -> str:
        return T.REVIEW_HEADER.format(
            category=T.category_name(question["category"]), n=state["count"] + 1, total=len(state["queue"])
        )

    def _series_finished(self, state: dict) -> bool:
        return state["count"] >= len(state["queue"])

    async def _finish(self, step: WaterfallStepContext, state: dict) -> DialogTurnResult:
        await step.context.send_activity(T.REVIEW_DONE_TEXT.format(correct=state["correct"], total=len(state["queue"])))
        return await step.end_dialog()
