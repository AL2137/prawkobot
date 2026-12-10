"""Dopasowanie wychodzących wiadomości do możliwości kanału (Web Chat, Teams, Facebook, SMS…).

Dialogi zawsze budują Adaptive Cards (cards/builders.py). Przed wysłaniem PrawkoBot przepuszcza
każdą wiadomość przez adapt_activity z profilem kanału, w którym toczy się rozmowa:

- kanał z Adaptive Cards (Web Chat, Direct Line, Emulator, Teams) dostaje kartę; jeśli przycisków
  jest więcej, niż kanał pokaże (Teams: do 6), grupa podobnych przycisków (np. działy) staje się
  listą rozwijaną Input.ChoiceSet, której wartość przychodzi w tych samych danych co kliknięcie;
- kanał bez kart (Facebook, Telegram pokazują je jako obrazek bez przycisków; Slack, SMS, e-mail)
  dostaje treść karty jako tekst, a przyciski jako szybkie odpowiedzi (suggested actions, imBack)
  albo, gdy kanał ich nie ma, jako podpowiedź „Napisz: …”.

Szybka odpowiedź wysyła zwykły tekst (TAK, A, „Dalej”, „Znaki drogowe”), który bot rozumie tak
samo jak kliknięcie przycisku, więc dialogi nie wiedzą, w jakim kanale działają. Napis na
przycisku jest równy wysyłanemu tekstowi, bo kanały różnie odsyłają title i value.

Możliwości kanałów: https://learn.microsoft.com/azure/bot-service/bot-service-channels-reference
"""

from __future__ import annotations

import mimetypes
from dataclasses import dataclass
from typing import List, Optional, Tuple

from botbuilder.schema import ActionTypes, Activity, Attachment, CardAction, SuggestedActions

from resources import texts_pl as T

ADAPTIVE_CARD = "application/vnd.microsoft.card.adaptive"


@dataclass(frozen=True)
class ChannelProfile:
    adaptive_cards: bool = True
    max_card_actions: Optional[int] = None  # None: bez limitu przycisków na karcie
    max_suggested_actions: int = 100  # 0: kanał nie ma szybkich odpowiedzi
    max_suggested_chars: Optional[int] = None  # limit długości napisu szybkiej odpowiedzi


_TEXT_ONLY = ChannelProfile(adaptive_cards=False, max_suggested_actions=0)

# Kanały spoza tej listy (np. własny klient Direct Line) dostają karty jak Web Chat.
PROFILES = {
    "msteams": ChannelProfile(adaptive_cards=True, max_card_actions=6, max_suggested_actions=0),
    # Messenger: do 13 szybkich odpowiedzi (Bot Service podaje 11), napis do 20 znaków.
    "facebook": ChannelProfile(adaptive_cards=False, max_suggested_actions=11, max_suggested_chars=20),
    "telegram": ChannelProfile(adaptive_cards=False, max_suggested_actions=100),
    "slack": _TEXT_ONLY,
    "sms": _TEXT_ONLY,
    "email": _TEXT_ONLY,
}


def profile_for(channel_id: Optional[str]) -> ChannelProfile:
    return PROFILES.get((channel_id or "").lower(), ChannelProfile())


def button_command(data: dict) -> Optional[str]:
    """Tekst, który zastępuje kliknięcie przycisku z danymi `data` w kanale bez kart.
    None oznacza przycisk zbędny w kanale tekstowym (np. „Zadaj kolejne pytanie”)."""
    if data.get("answer"):
        return str(data["answer"])
    if data.get("category"):
        return T.category_name(data["category"])
    return T.TEXT_COMMANDS.get(data.get("action"))


def adapt_activity(activity: Activity, profile: ChannelProfile) -> Activity:
    """Dopasowuje wiadomość do kanału (zmienia ją w miejscu i zwraca)."""
    cards = [a for a in activity.attachments or [] if a.content_type == ADAPTIVE_CARD and isinstance(a.content, dict)]
    if profile.adaptive_cards:
        for attachment in cards:
            _collapse_to_choice_set(attachment.content, profile.max_card_actions)
        return activity
    if activity.text:
        activity.text = _plain(activity.text)
    if not cards:
        return activity
    lines = [activity.text] if activity.text else []
    images: List[Attachment] = []
    commands: List[str] = []
    for attachment in cards:
        card_lines, card_images, card_commands = _card_to_text(attachment.content)
        lines += card_lines
        images += card_images
        commands += card_commands
    if commands and len(commands) <= profile.max_suggested_actions:
        # Skrócona nazwa działu nadal działa: bot rozpoznaje dział po początku nazwy (min. 4 znaki).
        labels = [_shorten(command, profile.max_suggested_chars) for command in commands]
        activity.suggested_actions = SuggestedActions(
            actions=[CardAction(type=ActionTypes.im_back, title=label, value=label) for label in labels]
        )
    elif commands:
        lines.append(T.TEXT_OPTIONS_HINT.format(options=" / ".join(commands)))
    activity.text = "\n".join(lines)
    activity.attachments = [a for a in activity.attachments if a not in cards] + images
    return activity


def _shorten(text: str, limit: Optional[int]) -> str:
    """Skraca napis do limitu znaków, nie przecinając słów („Pierwszeństwo przejazdu” -> „Pierwszeństwo”)."""
    if limit is None or len(text) <= limit:
        return text
    cut = text[: limit + 1]
    if " " not in cut:
        return text[:limit]
    words = cut[: cut.rfind(" ")].split()
    while len(words) > 1 and len(words[-1]) <= 2:  # bez wiszącego „i”, „w” na końcu
        words.pop()
    return " ".join(words)


def _plain(text: str) -> str:
    """Kanały tekstowe nie renderują Markdown: usuwamy pogrubienia **…**."""
    return text.replace("**", "")


def _card_to_text(card: dict) -> Tuple[List[str], List[Attachment], List[str]]:
    lines: List[str] = []
    images: List[Attachment] = []
    for block in card.get("body", []):
        kind = block.get("type")
        if kind == "TextBlock":
            lines.append(_plain(block.get("text", "")))
        elif kind == "FactSet":
            lines += [f"{fact['title']}: {fact['value']}" for fact in block.get("facts", [])]
        elif kind == "Image" and block.get("url"):
            images.append(
                Attachment(
                    content_type=mimetypes.guess_type(block["url"])[0] or "image/png",
                    content_url=block["url"],
                    name=block.get("altText"),
                )
            )
    commands = []
    for action in card.get("actions", []):
        command = button_command(action.get("data") or {}) if action.get("type") == "Action.Submit" else None
        if command and command not in commands:
            commands.append(command)
    return lines, images, commands


def _collapse_to_choice_set(card: dict, max_actions: Optional[int]) -> None:
    """Gdy przycisków jest za dużo, największą grupę przycisków różniących się tylko jedną wartością
    (np. category) zamienia na listę rozwijaną z przyciskiem „Wybierz”. Action.Submit dołącza
    wartość listy do swoich danych, więc bot dostaje to samo co po kliknięciu przycisku z grupy."""
    actions = card.get("actions") or []
    if max_actions is None or len(actions) <= max_actions:
        return
    groups: dict = {}
    for action in actions:
        keys = [key for key in (action.get("data") or {}) if key != "qid"]
        if action.get("type") == "Action.Submit" and len(keys) == 1:
            groups.setdefault(keys[0], []).append(action)
    if not groups:
        return
    key, members = max(groups.items(), key=lambda item: len(item[1]))
    rest = [action for action in actions if action not in members]
    if len(members) < 2 or len(rest) + 1 > max_actions:
        return
    card["body"].append(
        {
            "type": "Input.ChoiceSet",
            "id": key,
            "style": "compact",
            "value": str(members[0]["data"][key]),
            "choices": [{"title": action["title"], "value": str(action["data"][key])} for action in members],
        }
    )
    card["actions"] = [{"type": "Action.Submit", "title": T.BTN_CHOOSE, "data": {}}] + rest
