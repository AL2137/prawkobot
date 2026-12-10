"""Test API bota przez HTTP, tak jak robi to Azure Bot Service (bez Emulatora i bez Azure).

Skrypt wysyła aktywności Bot Framework na POST /api/messages działającego bota i odbiera
odpowiedzi na własnym małym serwerze (serviceUrl), który udaje kanał. Dzięki temu widać
surowe API: kod HTTP, treść wysłanej aktywności i karty zwrócone przez bota.

Uruchomienie z katalogu bot/ (bot musi działać w drugim oknie: python app.py):
    python -m tools.api_test               # scenariusz: health, token, powitanie, pomoc, nauka, odpowiedź
    python -m tools.api_test -v            # dodatkowo pełny JSON wysyłanych i odbieranych aktywności
    python -m tools.api_test --text "Kto ma pierwszeństwo na rondzie?"   # jedna własna wiadomość

Działa tylko z lokalnym botem bez MicrosoftAppId (bez uwierzytelniania). Wdrożony bot w Azure
odrzuca takie żądania kodem 401, bo wymaga tokenu Bot Connector (NFR-06).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from typing import List, Optional

from aiohttp import ClientSession, web

RECEIVER_PORT = 3979


class Conversation:
    def __init__(self, bot_url: str, verbose: bool):
        self.bot_url = bot_url.rstrip("/")
        self.verbose = verbose
        self.id = f"api-test-{uuid.uuid4().hex[:8]}"
        self.replies: List[dict] = []
        self.last_card: Optional[dict] = None

    # --- Serwer udający kanał: tu bot odsyła swoje odpowiedzi ---

    async def _receive(self, request: web.Request) -> web.Response:
        activity = await request.json()
        self.replies.append(activity)
        return web.json_response({"id": uuid.uuid4().hex})

    def receiver(self) -> web.Application:
        app = web.Application()
        app.router.add_post("/v3/conversations/{cid}/activities", self._receive)
        app.router.add_post("/v3/conversations/{cid}/activities/{reply_to}", self._receive)
        return app

    # --- Wysyłanie aktywności do bota ---

    def _activity(self, **fields) -> dict:
        return {
            "id": uuid.uuid4().hex,
            "channelId": "api-test",
            "serviceUrl": f"http://localhost:{RECEIVER_PORT}/",
            "from": {"id": "kursant-1", "name": "Kursant"},
            "recipient": {"id": "prawkobot", "name": "PrawkoBot"},
            "conversation": {"id": self.id},
            **fields,
        }

    async def send(self, session: ClientSession, label: str, **fields) -> List[dict]:
        activity = self._activity(**fields)
        self.replies = []
        async with session.post(f"{self.bot_url}/api/messages", json=activity) as response:
            status = response.status
        print(f"\n>>> {label}   [POST /api/messages -> HTTP {status}]")
        if self.verbose:
            print(json.dumps(activity, ensure_ascii=False, indent=2))
        if status >= 400:
            print("    Bot odrzucił żądanie. Czy działa lokalnie bez MicrosoftAppId w pliku .env?")
        for reply in self.replies:
            self._print_reply(reply)
        return self.replies

    def _print_reply(self, reply: dict) -> None:
        if reply.get("type") == "typing":
            print("<<< [bot pisze…]")
            return
        if reply.get("text"):
            print(f"<<< {reply['text']}")
        for attachment in reply.get("attachments") or []:
            card = attachment.get("content") or {}
            self.last_card = card
            texts = [b.get("text", "") for b in card.get("body", []) if b.get("type") == "TextBlock"]
            buttons = [a.get("title") for a in card.get("actions", [])]
            print("<<< [karta] " + " | ".join(t for t in texts if t))
            if buttons:
                print(f"    przyciski: {', '.join(buttons)}")
        if self.verbose:
            print(json.dumps(reply, ensure_ascii=False, indent=2))

    def button(self, **match) -> dict:
        """Dane przycisku z ostatniej karty (tak jak kliknięcie w Web Chat)."""
        for action in (self.last_card or {}).get("actions", []):
            data = action.get("data") or {}
            if all(data.get(k) == v for k, v in match.items()):
                return data
        raise SystemExit(f"Na ostatniej karcie nie ma przycisku {match}")


async def run(args) -> int:
    conversation = Conversation(args.url, args.verbose)
    runner = web.AppRunner(conversation.receiver())
    await runner.setup()
    await web.TCPSite(runner, "localhost", RECEIVER_PORT).start()
    try:
        async with ClientSession() as session:
            try:
                async with session.get(f"{conversation.bot_url}/health") as response:
                    print(f">>> GET /health -> HTTP {response.status}: {await response.text()}")
            except OSError:
                print(f"Bot nie odpowiada pod {conversation.bot_url}. Uruchom go w drugim oknie: python app.py")
                return 1
            async with session.post(f"{conversation.bot_url}/api/token") as response:
                print(f">>> POST /api/token -> HTTP {response.status}: {await response.text()}")
                print("    (lokalnie 503 jest poprawne: bez DIRECT_LINE_SECRET token nie jest wydawany)")

            if args.text:
                await conversation.send(session, f"wiadomość: {args.text}", type="message", text=args.text)
                return 0

            await conversation.send(
                session,
                "dołączenie do rozmowy (conversationUpdate)",
                type="conversationUpdate",
                membersAdded=[{"id": "kursant-1"}],
            )
            await conversation.send(session, "wiadomość: pomoc", type="message", text="pomoc")
            await conversation.send(
                session, "kliknięcie: Nauka tematyczna", type="message", value=conversation.button(action="learn")
            )
            await conversation.send(
                session, "kliknięcie: Znaki drogowe", type="message", value=conversation.button(category="znaki")
            )
            question = (
                conversation.button(answer="TAK") if _has(conversation, "TAK") else conversation.button(answer="A")
            )
            await conversation.send(session, f"kliknięcie: {question['answer']}", type="message", value=question)
            await conversation.send(session, "wiadomość: menu", type="message", text="menu")
            await conversation.send(session, "wiadomość: moje postępy", type="message", text="moje postępy")
            print("\nGotowe. Wszystkie wywołania API przeszły.")
            return 0
    finally:
        await runner.cleanup()


def _has(conversation: Conversation, answer: str) -> bool:
    return any((a.get("data") or {}).get("answer") == answer for a in (conversation.last_card or {}).get("actions", []))


def main() -> int:
    parser = argparse.ArgumentParser(description="Lokalny test API PrawkoBot (POST /api/messages)")
    parser.add_argument("--url", default="http://localhost:3978", help="adres bota (domyślnie http://localhost:3978)")
    parser.add_argument("--text", help="wyślij jedną własną wiadomość zamiast scenariusza")
    parser.add_argument("-v", "--verbose", action="store_true", help="pokaż pełny JSON aktywności")
    args = parser.parse_args()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main())
