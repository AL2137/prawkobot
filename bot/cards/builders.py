"""Adaptive Cards (schemat 1.3, obsługiwany przez Web Chat, Teams i Bot Framework Emulator).

Każdy przycisk to Action.Submit z polem data. Pole action wybiera tryb lub akcję, pole answer
niesie odpowiedź na pytanie, a qid identyfikuje pytanie, żeby kliknięcie w starą kartę nie
zostało policzone jako odpowiedź na bieżące pytanie.
"""

from __future__ import annotations

from typing import Iterable, List, Optional, Sequence, Tuple

from botbuilder.core import CardFactory
from botbuilder.schema import Attachment

from resources import texts_pl as T

SCHEMA = "http://adaptivecards.io/schemas/adaptive-card.json"


def _card(body: List[dict], actions: Optional[List[dict]] = None) -> Attachment:
    card = {"type": "AdaptiveCard", "$schema": SCHEMA, "version": "1.3", "body": body}
    if actions:
        card["actions"] = actions
    return CardFactory.adaptive_card(card)


def _text(text: str, **style) -> dict:
    return {"type": "TextBlock", "text": text, "wrap": True, **style}


def _submit(title: str, **data) -> dict:
    return {"type": "Action.Submit", "title": title, "data": data}


def menu_actions() -> List[dict]:
    return [
        _submit(T.MENU_LEARN, action="learn"),
        _submit(T.MENU_EXAM, action="exam"),
        _submit(T.MENU_REVIEW, action="review"),
        _submit(T.MENU_EXPERT, action="expert"),
        _submit(T.MENU_PROGRESS, action="progress"),
        _submit(T.MENU_HELP, action="help"),
    ]


def welcome_card() -> Attachment:
    body = [
        _text(T.WELCOME_TITLE, size="Large", weight="Bolder"),
        _text(T.WELCOME_TEXT),
        _text(T.PRIVACY_NOTICE, size="Small", isSubtle=True),
    ]
    return _card(body, menu_actions())


def menu_card() -> Attachment:
    body = [_text(T.MENU_TITLE, size="Medium", weight="Bolder"), _text(T.MENU_PROMPT_TEXT)]
    return _card(body, menu_actions())


def categories_card(categories: Sequence[Tuple[str, int]]) -> Attachment:
    body = [
        _text(T.CHOOSE_CATEGORY_TITLE, size="Medium", weight="Bolder"),
        _text(T.CHOOSE_CATEGORY_TEXT),
    ]
    actions = [
        _submit(T.CATEGORY_COUNT.format(name=T.category_name(cid), count=count), category=cid)
        for cid, count in categories
    ]
    actions.append(_submit(T.BTN_MENU, action="menu"))
    return _card(body, actions)


def _question_body(question: dict, header: str, extra: Iterable[str] = ()) -> List[dict]:
    body = [_text(header, size="Small", isSubtle=True, weight="Bolder")]
    for line in extra:
        body.append(_text(line, size="Small", isSubtle=True, spacing="None"))
    media = question.get("media")
    if media and media.get("url"):
        body.append(
            {
                "type": "Image",
                "url": media["url"],
                "altText": media.get("altText") or question["text"],  # NFR-12
                "size": "Stretch",
            }
        )
    body.append(_text(question["text"], size="Medium", weight="Bolder"))
    if question["type"] == "specialist":
        for letter, answer in question["answers"].items():
            body.append(_text(f"**{letter})** {answer}", spacing="Small"))
    return body


def question_card(question: dict, header: str, extra: Iterable[str] = ()) -> Attachment:
    if question["type"] == "basic":
        actions = [
            _submit("TAK", answer="TAK", qid=question["id"]),
            _submit("NIE", answer="NIE", qid=question["id"]),
        ]
    else:
        actions = [_submit(letter, answer=letter, qid=question["id"]) for letter in question["answers"]]
    return _card(_question_body(question, header, extra), actions)


def _answer_label(question: dict, letter: Optional[str]) -> str:
    if not letter:
        return T.ANSWER_NONE
    if question["type"] == "basic":
        return letter
    return f"{letter}) {question['answers'].get(letter, '')}"


def _explanation_blocks(
    question: dict, given: Optional[str], explanation: str, source: str, show_result: bool, note: str = ""
) -> List[dict]:
    blocks = []
    if show_result:
        correct = given == question["correct"]
        blocks.append(
            _text(
                T.ANSWER_CORRECT if correct else T.ANSWER_WRONG,
                size="Medium",
                weight="Bolder",
                color="Good" if correct else "Attention",
            )
        )
    if note:
        blocks.append(_text(note, color="Warning"))
    blocks.append(_text(T.ANSWER_YOURS.format(answer=_answer_label(question, given))))
    blocks.append(_text(T.ANSWER_RIGHT.format(answer=_answer_label(question, question["correct"])), weight="Bolder"))
    blocks.append(_text(explanation, spacing="Medium"))
    if question.get("legalBasis"):
        blocks.append(_text(T.LEGAL_BASIS.format(basis=question["legalBasis"]), size="Small", isSubtle=True))
    blocks.append(
        _text(
            T.EXPLANATION_AI_NOTE if source == "ai" else T.EXPLANATION_STATIC_NOTE,
            size="Small",
            isSubtle=True,
            spacing="None",
        )
    )
    return blocks


def _after_answer_actions(question: dict, reportable: bool) -> List[dict]:
    actions = [_submit(T.BTN_NEXT, action="next", qid=question["id"])]
    if reportable:
        actions.append(_submit(T.BTN_REPORT, action="report", qid=question["id"]))
    actions.append(_submit(T.BTN_MENU, action="menu"))
    return actions


def feedback_card(
    question: dict, given: Optional[str], explanation: str, source: str, reportable: bool = False
) -> Attachment:
    """Karta po odpowiedzi w nauce: wynik, poprawna odpowiedź, wyjaśnienie i „Dalej” (FR-04)."""
    body = [_text(question["text"], size="Small", isSubtle=True)]
    body += _explanation_blocks(question, given, explanation, source, show_result=True)
    return _card(body, _after_answer_actions(question, reportable))


def mistake_card(
    question: dict,
    given: Optional[str],
    timed_out: bool,
    explanation: str,
    source: str,
    header: str,
    reportable: bool = False,
) -> Attachment:
    """Przegląd błędu po egzaminie (FR-06)."""
    body = _question_body(question, header)
    note = T.EXAM_TIMEOUT_NOTE if timed_out else ""
    body += _explanation_blocks(question, given, explanation, source, show_result=False, note=note)
    return _card(body, _after_answer_actions(question, reportable))


def continue_card(title: str, text: str) -> Attachment:
    body = [_text(title, size="Medium", weight="Bolder"), _text(text)]
    return _card(body, [_submit(T.BTN_CONTINUE, action="continue"), _submit(T.BTN_MENU, action="menu")])


def exam_summary_card(result, wrong_questions: Sequence[dict]) -> Attachment:
    title = T.EXAM_RESULT_TITLE_PASSED if result.passed else T.EXAM_RESULT_TITLE_FAILED
    body = [
        _text(title, size="Large", weight="Bolder", color="Good" if result.passed else "Attention"),
        _text(
            T.EXAM_RESULT_SCORE.format(score=result.score, max_score=result.max_score, threshold=result.threshold),
            size="Medium",
        ),
    ]
    if wrong_questions:
        body.append(
            _text(
                T.EXAM_RESULT_ERRORS.format(
                    wrong=result.wrong_count, total=result.total, timeouts=len(result.timed_out_ids)
                )
            )
        )
        body.append(_text(T.EXAM_RESULT_WRONG_LIST, weight="Bolder", spacing="Medium"))
        for question in wrong_questions:
            text = question["text"]
            short = text if len(text) <= 90 else text[:87].rstrip() + "…"
            body.append(_text(f"- {short} ({question['points']} pkt)", size="Small", spacing="None"))
        actions = [_submit(T.BTN_SHOW_MISTAKES, action="mistakes"), _submit(T.BTN_MENU, action="menu")]
    else:
        body.append(_text(T.EXAM_RESULT_NO_ERRORS))
        actions = [_submit(T.BTN_MENU, action="menu")]
    return _card(body, actions)


def progress_card(stats, max_score: int, threshold: int, daily=None) -> Attachment:
    body = [_text(T.PROGRESS_TITLE, size="Large", weight="Bolder")]
    if stats.answers == 0 and stats.exam_count == 0:
        body.append(_text(T.PROGRESS_EMPTY))
        return _card(body, menu_actions())
    body.append(
        _text(T.PROGRESS_OVERALL.format(answers=stats.answers, pct=stats.pct, distinct=stats.distinct_questions))
    )
    if daily is not None and daily.goal > 0:
        template = T.PROGRESS_DAILY_DONE if daily.goal_met else T.PROGRESS_DAILY
        body.append(_text(template.format(today=daily.answers_today, goal=daily.goal)))
        body.append(_text(T.PROGRESS_STREAK.format(streak=daily.streak) if daily.streak else T.PROGRESS_STREAK_NONE))
    if stats.exam_count:
        body.append(
            _text(
                T.PROGRESS_EXAMS.format(
                    count=stats.exam_count,
                    passed=stats.exams_passed,
                    best=stats.best_exam,
                    last=stats.last_exam,
                    max_score=max_score,
                )
            )
        )
    else:
        body.append(_text(T.PROGRESS_NO_EXAMS))
    if stats.categories:
        body.append(_text(T.PROGRESS_CATEGORY_HEADER, weight="Bolder", spacing="Medium"))
        facts = [
            {
                "title": T.category_name(c.category),
                "value": T.PROGRESS_CATEGORY_ROW.format(pct=c.pct, correct=c.correct, answers=c.answers),
            }
            for c in sorted(stats.categories.values(), key=lambda c: T.category_name(c.category))
        ]
        body.append({"type": "FactSet", "facts": facts})
    actions = menu_actions()
    if stats.weakest_category:
        name = T.category_name(stats.weakest_category)
        body.append(_text(T.PROGRESS_WEAKEST.format(name=name)))
        # Przycisk ćwiczenia zastępuje „Pomoc”, żeby karta miała najwyżej 6 przycisków (Teams).
        practice = _submit(T.BTN_PRACTICE.format(name=name), action="learn", category=stats.weakest_category)
        actions = [practice] + [a for a in actions if a["data"].get("action") != "help"]
    body.append(
        _text(T.PROGRESS_READY if stats.recent_exams_passed else T.PROGRESS_NOT_READY.format(threshold=threshold))
    )
    return _card(body, actions)


def yes_no_card(text: str) -> Attachment:
    return _card([_text(text, weight="Bolder")], [_submit(T.BTN_YES, answer="tak"), _submit(T.BTN_NO, answer="nie")])


def expert_answer_card(text: str, note: str = "") -> Attachment:
    body = [_text(text)]
    if note:
        body.append(_text(note, size="Small", isSubtle=True))
    return _card(body, [_submit(T.BTN_ASK_AGAIN, action="ask"), _submit(T.BTN_MENU, action="menu")])


def expert_static_card(related: Sequence[dict]) -> Attachment:
    body = [_text(T.EXPERT_NO_AI, weight="Bolder")]
    for question in related:
        body.append(_text(question["text"], weight="Bolder", spacing="Medium"))
        body.append(_text(T.ANSWER_RIGHT.format(answer=_answer_label(question, question["correct"]))))
        if question.get("staticExplanation"):
            body.append(_text(question["staticExplanation"], spacing="None"))
        if question.get("legalBasis"):
            body.append(_text(T.LEGAL_BASIS.format(basis=question["legalBasis"]), size="Small", isSubtle=True))
    return _card(body, [_submit(T.BTN_ASK_AGAIN, action="ask"), _submit(T.BTN_MENU, action="menu")])
