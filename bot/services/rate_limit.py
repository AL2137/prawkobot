"""Limit żądań w przesuwanym oknie czasu (przegląd bezpieczeństwa, Z-2).

Chroni budżet Azure OpenAI („Zapytaj eksperta”, globalny limit wywołań AI) i publiczny
endpoint /api/token. Liczniki są w pamięci jednej instancji App Service: po restarcie
zaczynają się od zera, a przy kilku instancjach każda liczy osobno. Dla projektu z jedną
instancją (plan B1/F1) to wystarcza i nie wymaga dodatkowej usługi (np. Redis).
"""

from __future__ import annotations

import math
import time
from collections import deque
from typing import Callable, Deque, Dict


class RateLimiter:
    """Najwyżej `limit` trafień na klucz w ciągu `window_seconds`. Limit ≤ 0 wyłącza ograniczenie."""

    def __init__(
        self,
        limit: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = 10_000,
    ):
        self.limit = limit
        self.window_seconds = window_seconds
        self._clock = clock
        self._max_keys = max_keys
        self._hits: Dict[str, Deque[float]] = {}

    def hit(self, key: str) -> bool:
        """Rejestruje trafienie i zwraca True, jeśli mieści się w limicie. Odrzucone trafienia
        nie są liczone, więc ponawianie prób nie wydłuża blokady."""
        if self.limit <= 0:
            return True
        now = self._clock()
        if key not in self._hits and len(self._hits) >= self._max_keys:
            self._prune(now)
        hits = self._hits.setdefault(key, deque())
        self._expire(hits, now)
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        return True

    def retry_after(self, key: str) -> int:
        """Liczba sekund (w górę), po której zwolni się miejsce dla klucza; 0, jeśli już jest."""
        if self.limit <= 0:
            return 0
        hits = self._hits.get(key)
        if not hits:
            return 0
        now = self._clock()
        self._expire(hits, now)
        if len(hits) < self.limit:
            return 0
        return max(1, math.ceil(hits[0] + self.window_seconds - now))

    def tracked_keys(self) -> int:
        return len(self._hits)

    def _expire(self, hits: Deque[float], now: float) -> None:
        while hits and hits[0] <= now - self.window_seconds:
            hits.popleft()

    def _prune(self, now: float) -> None:
        """Usuwa klucze bez aktywnych trafień; gdy to nie wystarcza, najstarsze klucze."""
        for key in list(self._hits):
            self._expire(self._hits[key], now)
            if not self._hits[key]:
                del self._hits[key]
        while len(self._hits) >= self._max_keys:
            del self._hits[next(iter(self._hits))]
