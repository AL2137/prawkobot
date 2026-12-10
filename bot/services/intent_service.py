"""Rozpoznawanie intencji z tekstu (FR-11) i poleceń globalnych (FR-12).

Najpierw działają deterministyczne reguły słów kluczowych (szybkie i darmowe), a dopiero gdy
nic nie pasuje, opcjonalnie klasyfikacja przez Azure OpenAI.
"""

from __future__ import annotations

import re
from typing import Optional

from services.ai_service import AiService
from services.question_service import strip_diacritics

LEARN = "learn"
EXAM = "exam"
REVIEW = "review"
PROGRESS = "progress"
EXPERT = "expert"
HELP = "help"
MENU = "menu"
CANCEL = "cancel"
RESET = "reset"
NONE = "none"

MENU_INTENTS = (LEARN, EXAM, REVIEW, PROGRESS, EXPERT, HELP, RESET)

# Polecenia globalne rozpoznawane tylko wtedy, gdy stanowią całą wiadomość, żeby np. pytanie
# „co oznacza znak stop?” nie przerywało rozmowy.
_GLOBAL_COMMANDS = {
    HELP: {"pomoc", "help", "pomocy", "?", "co umiesz", "jak to dziala", "instrukcja"},
    MENU: {"menu", "start", "/start", "menu glowne", "glowne menu", "powrot", "wroc", "home"},
    CANCEL: {"anuluj", "przerwij", "koniec", "zakoncz", "cancel", "stop", "wyjdz"},
}

# Reguły dla wyboru trybu: fragmenty słów (bez polskich znaków), kolejność ma znaczenie.
_INTENT_PATTERNS = [
    (RESET, r"\b(wyczysc|resetuj|reset|usun)\w*\b.*\b(postep|dane|histori|wynik)"),
    (PROGRESS, r"\b(postep|statystyk|moje wyniki|pokaz wyniki|wyniki|jak mi idzie|ranking)"),
    (REVIEW, r"\b(powtork|powtorz|slab|moje bledy|bledy|pomylk)"),
    (EXAM, r"\b(egzamin|symulac|test probny|probny|sprawdzian)"),
    (LEARN, r"\b(nauk|uczyc|ucze sie|tematyczn|dzial|kategori|cwicz|trening|quiz)"),
    (EXPERT, r"\b(ekspert|zapytaj|mam pytanie|chce zapytac|przepis)"),
    (HELP, r"\b(pomoc|pomoz|co potrafisz|co umiesz|jak dziala)"),
]

_BUTTON_ACTIONS = {LEARN, EXAM, REVIEW, PROGRESS, EXPERT, HELP, MENU, CANCEL, RESET}


def normalize(text: Optional[str]) -> str:
    text = strip_diacritics((text or "").lower())
    text = re.sub(r"[^\w\s?/]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def global_command(text: Optional[str]) -> Optional[str]:
    normalized = normalize(text)
    for command, phrases in _GLOBAL_COMMANDS.items():
        if normalized in phrases:
            return command
    return None


def rule_intent(text: Optional[str]) -> Optional[str]:
    normalized = normalize(text)
    if not normalized:
        return None
    if normalized in _BUTTON_ACTIONS:
        return normalized
    if normalized == "ask":  # przycisk „Zadaj kolejne pytanie” ze starszej karty
        return EXPERT
    command = global_command(normalized)
    if command:
        return command
    if is_question(normalized):
        # „Ile pytań jest na egzaminie?” to pytanie merytoryczne, a nie wybór trybu.
        return None
    for intent, pattern in _INTENT_PATTERNS:
        if re.search(pattern, normalized):
            return intent
    return None


def is_question(normalized: str) -> bool:
    return normalized.endswith("?") and len(normalized.split()) >= 2


def looks_like_question(text: Optional[str]) -> bool:
    normalized = normalize(text)
    return is_question(normalized) or len(normalized.split()) >= 4


class IntentService:
    def __init__(self, ai_service: AiService):
        self._ai = ai_service

    async def recognize(self, text: Optional[str]) -> str:
        """Zwraca intencję. Pytanie merytoryczne bez dopasowanej reguły kieruje do eksperta."""
        intent = rule_intent(text)
        if intent:
            return intent
        if not text or not text.strip():
            return NONE
        if is_question(normalize(text)):
            return EXPERT
        if self._ai.available:
            label = await self._ai.classify_intent(text, MENU_INTENTS + (NONE,))
            if label:
                return label
        return EXPERT if looks_like_question(text) else NONE
