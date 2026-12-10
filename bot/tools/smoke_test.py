"""Szybki test dymny całego bota na TestAdapter z Bot Framework (bez sieci i bez Azure).

Przechodzi scenariusze: powitanie, nauka tematyczna (seria 10 pytań), pomoc w trakcie,
kliknięcie starej karty, postępy, powtórka słabych stron, egzamin z przerwaniem, pełny
egzamin z wynikiem 74 pkt i przeglądem błędów, przekroczenie czasu, ekspert bez AI,
reset postępów, a także wyjaśnienia z atrapą Azure OpenAI i fallback przy awarii AI.

Uruchomienie z katalogu bot/:  python -m tools.smoke_test   (opcja -v wypisuje rozmowę)
Pełne testy jednostkowe i dialogowe (pytest) są w osobnym etapie projektu (dokument 03).
"""

import asyncio
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
# Test zawsze działa lokalnie, niezależnie od ustawień w .env.
for name in ("COSMOS_ENDPOINT", "AZURE_OPENAI_ENDPOINT", "APPLICATIONINSIGHTS_CONNECTION_STRING"):
    os.environ[name] = ""

from botbuilder.core import ConversationState, MemoryStorage
from botbuilder.core.adapters import TestAdapter
from botbuilder.schema import Activity, ActivityTypes, ChannelAccount

import app as appmod
from bot.prawko_bot import PrawkoBot
from config import DefaultConfig
from dialogs.main_dialog import MainDialog

VERBOSE = "-v" in sys.argv


class FakeCompletions:
    def __init__(self, mode):
        self.mode = mode
        self.calls = 0

    async def create(self, model, messages, temperature, max_tokens):
        self.calls += 1
        sys_prompt = messages[0]["content"]
        user = messages[1]["content"]
        if self.mode == "fail":
            raise RuntimeError("AI down")
        if "Klasyfikujesz" in sys_prompt:
            text = "none"
        elif "pogod" in user:
            text = "POZA_TEMATEM"
        else:
            text = "To jest wyjaśnienie AI (test)."

        class M:  # noqa
            pass

        m = M()
        m.message = M()
        m.message.content = text
        r = M()
        r.choices = [m]
        return r


class FakeClient:
    def __init__(self, mode="ok"):
        self.chat = type("C", (), {})()
        self.chat.completions = FakeCompletions(mode)


def describe(activity):
    if activity.type == ActivityTypes.typing:
        return "[typing]"
    if activity.attachments:
        card = activity.attachments[0].content
        texts = [b.get("text", "") for b in card.get("body", []) if b.get("type") == "TextBlock"]
        actions = [a["title"] for a in card.get("actions", [])]
        return "[CARD] " + " | ".join(t[:70] for t in texts[:4]) + f"  {{{', '.join(actions)}}}"
    return (activity.text or "")[:160]


class Harness:
    def __init__(self, ai_mode=None):
        cfg = DefaultConfig()
        services, _ = appmod.create_services(cfg)
        if ai_mode:
            from services.ai_service import AiService

            services.ai = AiService(client=FakeClient(ai_mode), timeout_seconds=2)
            services.intents._ai = services.ai
        self.services = services
        self.state = ConversationState(MemoryStorage())
        self.bot = PrawkoBot(self.state, MainDialog(services))
        self.adapter = TestAdapter(self.bot.on_turn)
        self.log = []

    async def send(self, text=None, value=None):
        act = Activity(type=ActivityTypes.message, text=text, value=value)
        await self.adapter.receive_activity(act)
        out = []
        while self.adapter.activity_buffer:
            out.append(self.adapter.activity_buffer.pop(0))
        if VERBOSE:
            print(f">>> {text!r} {value or ''}")
            for a in out:
                print("   ", describe(a))
        return out

    async def join(self):
        act = Activity(
            type=ActivityTypes.conversation_update,
            members_added=[ChannelAccount(id="user1")],
        )
        await self.adapter.receive_activity(act)
        out = list(self.adapter.activity_buffer)
        self.adapter.activity_buffer.clear()
        if VERBOSE:
            print(">>> [join]")
            for a in out:
                print("   ", describe(a))
        return out


def last_card(out):
    for a in reversed(out):
        if a.attachments:
            return a.attachments[0].content
    return None


def card_qid(card):
    for a in card.get("actions", []):
        if "qid" in a["data"]:
            return a["data"]["qid"]


async def answer_current(h, out, correct=True, questions=None):
    card = last_card(out)
    qid = card_qid(card)
    q = await h.services.questions.get(qid)
    ans = q["correct"] if correct else [k for k in q["answers"] if k != q["correct"]][0]
    return await h.send(value={"answer": ans, "qid": qid}), q


async def main():
    h = Harness()
    out = await h.join()
    assert last_card(out)["body"][0]["text"].startswith("Cześć"), "welcome"

    # --- Nauka tematyczna (kliknięcia z prawdziwymi danymi przycisków, z identyfikatorem karty) ---
    welcome = last_card(out)

    def button(card, title_part):
        return next(a["data"] for a in card["actions"] if title_part in a["title"])

    out = await h.send(value=button(welcome, "Nauka"))
    categories = last_card(out)
    assert "Wybierz dział" in json.dumps(categories, ensure_ascii=False)
    # Przycisk ze starszej karty powitalnej nie może już przełączyć trybu.
    stale = await h.send(value=button(welcome, "Egzamin"))
    assert len(stale) == 1 and "starszej wiadomości" in stale[0].text, describe(stale[0])
    out = await h.send(value=button(categories, "Znaki"))
    # Ponowne kliknięcie działu z tej samej (już nieaktualnej) karty też jest ignorowane.
    stale = await h.send(value=button(categories, "Prędkość"))
    assert len(stale) == 1 and "starszej wiadomości" in stale[0].text, describe(stale[0])
    q_out = out
    for i in range(10):
        card = last_card(q_out)
        qid = card_qid(card)
        q = await h.services.questions.get(qid)
        assert q["category"] == "znaki", q
        out, _ = await answer_current(h, q_out, correct=(i % 2 == 0))
        fb = json.dumps(last_card(out), ensure_ascii=False)
        assert ("Dobrze" in fb) == (i % 2 == 0), fb
        q_out = await h.send(value={"action": "next", "qid": qid})
    assert "Seria ukończona" in json.dumps(last_card(q_out), ensure_ascii=False), describe(q_out[-1])
    assert "5 z 10" in json.dumps(last_card(q_out), ensure_ascii=False)
    out = await h.send(value={"action": "continue"})
    assert card_qid(last_card(out))
    # stale click on old card
    out2 = await h.send(value={"answer": "TAK", "qid": "Q-9999"})
    assert "wcześniejszego pytania" in out2[0].text
    # typed answer invalid
    out3 = await h.send(text="może")
    assert "Odpowiedz" in out3[0].text
    # help mid-dialog keeps prompt
    out4 = await h.send(text="pomoc")
    assert "Jak ze mną rozmawiać" in out4[0].text
    # typed answer valid
    q = await h.services.questions.get(card_qid(last_card(out)))
    typed = q["correct"].lower()
    out5 = await h.send(text=typed)
    assert "Dobrze" in json.dumps(last_card(out5), ensure_ascii=False)
    # menu
    out = await h.send(text="menu")
    assert "Co robimy" in json.dumps(last_card(out), ensure_ascii=False)

    # --- Postępy ---
    out = await h.send(value={"action": "progress"})
    pc = json.dumps(last_card(out), ensure_ascii=False)
    assert "Odpowiedzi: 11" in pc, pc
    assert "Znaki drogowe" in pc

    # --- Powtórka ---
    out = await h.send(text="powtórka")
    n_review = int(re.search(r"do powtórki: (\d+)", out[0].text).group(1))
    assert 3 <= n_review <= 5
    q_out = out
    for _ in range(n_review):
        out, q = await answer_current(h, q_out, correct=True)
        q_out = await h.send(text="dalej")
    assert f"Poprawnie: {n_review} z {n_review}" in q_out[0].text, describe(q_out[0])
    assert "Co robimy" in json.dumps(last_card(q_out), ensure_ascii=False)
    out = await h.send(value={"action": "review"})
    # Po poprawieniu wszystkich błędów na dziś nie ma powtórek (Leitner: wrócą jutro).
    assert "Na dziś nie masz nic do powtórki" in out[0].text, describe(out[0])

    # --- Egzamin z przerwaniem ---
    out = await h.send(value={"action": "exam"})
    assert "Egzamin próbny" in out[0].text
    assert "pytanie 1/32" in json.dumps(last_card(out), ensure_ascii=False)
    out = await h.send(text="przerwij")
    assert "przerwać egzamin" in json.dumps(last_card(out), ensure_ascii=False)
    out = await h.send(value={"answer": "nie"})
    assert out[0].text == "Kontynuujemy egzamin.", describe(out[0])
    assert "pytanie 1/32" in json.dumps(last_card(out), ensure_ascii=False)
    out = await h.send(text="menu")
    out = await h.send(value={"answer": "tak"})
    assert "przerwany" in out[0].text
    assert "Co robimy" in json.dumps(last_card(out), ensure_ascii=False)

    # --- Pełny egzamin ---
    out = await h.send(text="chcę zrobić egzamin")
    q_out = out
    exam_qs = []
    for i in range(32):
        card = json.dumps(last_card(q_out), ensure_ascii=False)
        assert f"pytanie {i + 1}/32" in card, card[:300]
        assert "Dobrze" not in card
        q_out, q = await answer_current(h, q_out, correct=(i >= 2))  # 2 błędy
        exam_qs.append(q)
    types = [q["type"] for q in exam_qs]
    assert types == ["basic"] * 20 + ["specialist"] * 12
    pts = sum(q["points"] for q in exam_qs)
    assert pts == 74, pts
    lost = exam_qs[0]["points"] + exam_qs[1]["points"]
    summary = json.dumps(last_card(q_out), ensure_ascii=False)
    assert f"{74 - lost} z 74" in summary
    assert "ZDANY" in summary
    expected_pass = 74 - lost >= 68
    assert ("NIEZDANY" in summary) == (not expected_pass)
    out = await h.send(value={"action": "mistakes"})
    mc = json.dumps(last_card(out), ensure_ascii=False)
    assert "Błąd 1/2" in mc, mc
    out = await h.send(value={"action": "next", "qid": card_qid(last_card(out))})
    assert "Błąd 2/2" in json.dumps(last_card(out), ensure_ascii=False)
    out = await h.send(value={"action": "next", "qid": card_qid(last_card(out))})
    assert "To wszystkie błędy" in out[0].text
    uid = list(h.services.progress._repository._attempts)[0]
    stats = await h.services.progress.stats(uid)
    assert stats.exam_count == 1

    # --- Timeout w egzaminie ---
    import time as _t

    out = await h.send(value={"action": "exam"})
    real = _t.time
    _t.time = lambda: real() + 100
    try:
        out, q = await answer_current(h, out, correct=True)
    finally:
        _t.time = real
    assert "Czas minął" in out[0].text, describe(out[0])
    out = await h.send(text="anuluj")
    out = await h.send(text="tak")

    # --- Ekspert bez AI ---
    out = await h.send(text="Kto ma pierwszeństwo na skrzyżowaniu równorzędnym?")
    ec = json.dumps(last_card(out), ensure_ascii=False)
    assert "Asystent AI jest teraz niedostępny" in ec and "prawej" in ec, ec
    out = await h.send(text="jaka będzie jutro pogoda w Krakowie?")
    assert "nie znalazłem w bazie nic" in json.dumps(last_card(out), ensure_ascii=False)
    out = await h.send(value={"action": "ask"})
    assert "Zadaj pytanie" in out[0].text
    out = await h.send(text="anuluj")
    assert out[0].text == "Przerwano. Wracamy do menu."

    # --- Reset ---
    out = await h.send(text="wyczyść postępy")
    assert "usunąć wszystkie" in json.dumps(last_card(out), ensure_ascii=False)
    out = await h.send(text="tak")
    assert "usunięte" in out[0].text
    out = await h.send(value={"action": "progress"})
    assert "Nie masz jeszcze" in json.dumps(last_card(out), ensure_ascii=False)

    # --- Nieznany tekst ---
    out = await h.send(text="banan")
    assert "Nie do końca rozumiem" in out[0].text

    # --- Z AI (fake) ---
    h2 = Harness(ai_mode="ok")
    out = await h2.send(text="hej")
    assert "Cześć" in json.dumps(last_card(out), ensure_ascii=False)
    out = await h2.send(value={"action": "learn"})
    out = await h2.send(text="znaki")
    out, q = await answer_current(h2, out, correct=False)
    fb = json.dumps(last_card(out), ensure_ascii=False)
    assert "wyjaśnienie AI" in fb and "wygenerowane przez AI" in fb, fb
    assert any(a.type == ActivityTypes.typing for a in out)
    out = await h2.send(text="menu")
    out = await h2.send(text="Czy mogę jechać 60 km/h w nocy w mieście?")
    assert "wyjaśnienie AI" in json.dumps(last_card(out), ensure_ascii=False)
    out = await h2.send(text="jaka będzie pogoda jutro?")
    assert "tylko o przepisach" in json.dumps(last_card(out), ensure_ascii=False)

    # --- AI awaria -> fallback ---
    h3 = Harness(ai_mode="fail")
    await h3.send(value={"action": "learn"})
    out = await h3.send(value={"category": "predkosc"})
    out, q = await answer_current(h3, out, correct=True)
    fb = json.dumps(last_card(out), ensure_ascii=False)
    assert q["staticExplanation"][:30] in fb and "z bazy pytań" in fb, fb

    print("SMOKE OK: wszystkie scenariusze przeszły")


asyncio.run(main())
