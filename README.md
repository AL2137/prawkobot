# PrawkoBot

Chatbot po polsku do nauki na egzamin teoretyczny prawa jazdy kat. B. Projekt zaliczeniowy na Azure for Students: Python, Bot Framework SDK 4.17, Azure AI Bot Service, Azure OpenAI, Cosmos DB.

Tryby: nauka tematyczna, egzamin próbny (32 pytania, 74 pkt, próg 68), powtórka słabych stron, „Zapytaj eksperta” (AI), moje postępy. Bot działa w Web Chat, Teams, Facebook Messenger, Telegramie, Slacku i SMS: sam dopasowuje odpowiedzi do możliwości kanału.

## Struktura repozytorium

| Ścieżka | Zawartość |
|---|---|
| [`bot/`](bot/) | Kod bota, testy, skrypty wdrożenia. Opis kodu: [bot/README.md](bot/README.md) |
| [`07-przekazanie-dla-agentow.md`](07-przekazanie-dla-agentow.md) | Stan projektu, zasady, znane problemy (dla nowych osób i agentów AI) |
| [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | Automatyczne testy przy każdym pushu i pull requeście |

## Uruchomienie lokalnie (Windows)

Bez żadnych usług Azure: pytania z pliku, stan w pamięci, wyjaśnienia z bazy. Potrzebny Python 3.11–3.14.

**PowerShell:**
```powershell
cd ścieżka\do\repozytorium\bot
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass   # w każdym nowym oknie
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python app.py                     # bot na http://localhost:3978/api/messages
```

**Wiersz polecenia (cmd):**
```bat
cd ścieżka\do\repozytorium\bot
python -m venv .venv
.venv\Scripts\activate.bat
pip install -r requirements-dev.txt
python app.py
```

Rozmowę z botem prowadzi się w [Bot Framework Emulator](https://github.com/microsoft/BotFramework-Emulator/releases) (adres `http://localhost:3978/api/messages`, App ID i hasło puste).

## Testy

Z katalogu `bot`, z aktywnym `.venv`:
```powershell
python -m pytest              # testy jednostkowe, dialogowe i HTTP
ruff check .                  # lint
ruff format --check .         # formatowanie (ruff format . poprawia)
python -m tools.smoke_test    # wszystkie scenariusze rozmowy
```

To samo uruchamia CI na GitHubie (Linux z Pythonem 3.11 jak w App Service oraz Windows).

## Praca w zespole

- **Podział:** kod bota jest w `bot/`. Podłączenie kanałów (Teams, Facebook, inne) odbywa się w Azure AI Bot Service, bez zmian w kodzie; jak bot dopasowuje odpowiedzi do kanału, opisuje [bot/README.md](bot/README.md) (`cards/channels.py`).
- **Zmiany przez gałęzie i pull requesty:** `git switch -c nazwa-zmiany`, commit, `git push -u origin nazwa-zmiany`, potem pull request do `main`. Scalamy po zielonym CI.
- **Sekrety nigdy w repozytorium.** Klucze Azure są tylko w `bot/.env` (ignorowany przez git) i w Key Vault. Wzór zmiennych: [bot/.env.example](bot/.env.example).
- **Teksty dla użytkownika** tylko w `bot/resources/texts_pl.py`.
- **Każda funkcja musi działać bez Azure OpenAI** (fallback do wyjaśnień z bazy) i lokalnie bez Azure.
- **Nic na Azure** (wdrożenie, usuwanie zasobów, zmiana ustawień) bez zgody właściciela subskrypcji.

## Wdrożenie na Azure

Wdrażamy ręcznie w Azure Portal; skryptów automatycznego wdrożenia nie ma w repozytorium. Paczkę ZIP z kodem buduje `python deploy/package.py` (z katalogu `bot`), a potrzebne ustawienia App Service opisuje [bot/README.md](bot/README.md#wdrożenie-ręczne-na-azure).
