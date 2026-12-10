"""ActivityHandler bota: powitanie (FR-01) i przekazanie wiadomości do MainDialog."""

from __future__ import annotations

import time
import uuid
from typing import List

from botbuilder.core import ActivityHandler, ConversationState, TurnContext
from botbuilder.dialogs import Dialog, DialogSet, DialogTurnStatus
from botbuilder.schema import Activity, ChannelAccount

from cards import builders, channels
from dialogs.common import card_message
from resources import texts_pl as T
from services import telemetry

ADAPTIVE_CARD = "application/vnd.microsoft.card.adaptive"
SENT_CARDS_KEY = "prawkobot.sent_card_ids"


def _stamp_submit_actions(node, card_id: str) -> None:
    """Dopisuje identyfikator karty (cid) do danych każdego przycisku Action.Submit."""
    if isinstance(node, dict):
        if node.get("type") == "Action.Submit":
            node["data"] = {**(node.get("data") or {}), "cid": card_id}
        for child in node.values():
            _stamp_submit_actions(child, card_id)
    elif isinstance(node, list):
        for child in node:
            _stamp_submit_actions(child, card_id)


def normalize_submit(context: TurnContext) -> None:
    """Kliknięcie Action.Submit przychodzi jako wiadomość bez tekstu z danymi w value.
    Przepisujemy je na tekst, żeby prompty tekstowe i rozpoznawanie poleceń działały jednakowo."""
    activity = context.activity
    value = activity.value if isinstance(activity.value, dict) else None
    if value and not (activity.text or "").strip():
        activity.text = str(value.get("answer") or value.get("action") or value.get("category") or "")


class PrawkoBot(ActivityHandler):
    def __init__(self, conversation_state: ConversationState, dialog: Dialog):
        self.conversation_state = conversation_state
        self.dialog = dialog
        self._dialog_state = conversation_state.create_property("DialogState")
        self._dialogs = DialogSet(self._dialog_state)
        self._dialogs.add(dialog)
        # Identyfikatory kart z ostatniej tury, w której bot wysłał karty. Tylko ich przyciski są aktywne.
        self._active_cards = conversation_state.create_property("ActiveCardIds")
        self._welcomed = conversation_state.create_property("Welcomed")

    async def _prepare_outgoing(self, context: TurnContext, activities: List[Activity], next_send):
        """Dopasowuje wiadomości do kanału (karty, lista rozwijana albo tekst z szybkimi
        odpowiedziami: cards/channels.py), a potem znakuje karty identyfikatorem cid."""
        profile = channels.profile_for(context.activity.channel_id)
        sent = context.turn_state.setdefault(SENT_CARDS_KEY, [])
        for activity in activities:
            channels.adapt_activity(activity, profile)
            for attachment in activity.attachments or []:
                if attachment.content_type == ADAPTIVE_CARD and isinstance(attachment.content, dict):
                    card_id = uuid.uuid4().hex[:12]
                    _stamp_submit_actions(attachment.content, card_id)
                    sent.append(card_id)
        return await next_send()

    async def on_turn(self, turn_context: TurnContext):
        started = time.perf_counter()
        turn_context.on_send_activities(self._prepare_outgoing)
        await super().on_turn(turn_context)
        sent = turn_context.turn_state.get(SENT_CARDS_KEY)
        if sent:
            await self._active_cards.set(turn_context, sent)
        # Zapis stanu rozmowy (w Azure: Cosmos DB, kontener botstate) po każdej turze.
        await self.conversation_state.save_changes(turn_context)
        telemetry.track_event(
            "TurnHandled",
            {
                "activityType": turn_context.activity.type,
                "channel": turn_context.activity.channel_id,
                "durationMs": round((time.perf_counter() - started) * 1000),
            },
        )

    async def on_members_added_activity(self, members_added: list[ChannelAccount], turn_context: TurnContext):
        for member in members_added:
            if member.id != turn_context.activity.recipient.id:
                await self._send_welcome_once(turn_context)

    async def on_event_activity(self, turn_context: TurnContext):
        # Strona demo z Web Chat może wysłać zdarzenie webchat/join, bo Direct Line
        # nie zawsze generuje conversationUpdate przed pierwszą wiadomością użytkownika.
        if turn_context.activity.name == "webchat/join":
            await self._send_welcome_once(turn_context)

    async def _send_welcome_once(self, turn_context: TurnContext) -> None:
        # Web Chat może dostać i conversationUpdate, i webchat/join: powitanie tylko raz na rozmowę.
        if await self._welcomed.get(turn_context, False):
            return
        await self._welcomed.set(turn_context, True)
        await turn_context.send_activity(card_message(builders.welcome_card()))

    async def on_message_activity(self, turn_context: TurnContext):
        if await self._is_stale_click(turn_context):
            # Przycisk ze starszej wiadomości w historii czatu nie może przełączać rozmowy.
            await turn_context.send_activity(T.STALE_BUTTON)
            return
        normalize_submit(turn_context)
        dialog_context = await self._dialogs.create_context(turn_context)
        result = await dialog_context.continue_dialog()
        if result.status == DialogTurnStatus.Empty:
            await dialog_context.begin_dialog(self.dialog.id, {"initial_text": turn_context.activity.text or ""})

    async def _is_stale_click(self, turn_context: TurnContext) -> bool:
        value = turn_context.activity.value
        if not isinstance(value, dict) or not value.get("cid"):
            return False
        active = await self._active_cards.get(turn_context, list) or []
        return value["cid"] not in active
