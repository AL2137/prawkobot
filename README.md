# PrawkoBot

Chatbot po polsku do nauki na egzamin teoretyczny prawa jazdy kategorii B. Napisany w Pythonie na Bot Framework SDK; w Azure korzysta z Azure AI Bot Service, Azure OpenAI, Cosmos DB i Application Insights, a lokalnie działa bez żadnych usług chmurowych.

## Funkcje

- **Nauka tematyczna:** pytania z wybranego działu, wynik i wyjaśnienie po każdej odpowiedzi.
- **Egzamin próbny** jak na prawdziwym egzaminie: 32 pytania, 74 pkt, próg 68 pkt, limity czasu, bez powrotu do poprzednich pytań, a na koniec przegląd błędów z wyjaśnieniami.
- **Powtórki rozłożone w czasie** (system Leitnera): pytania z błędną odpowiedzią wracają od razu, a opanowane coraz rzadziej.
- **Moje postępy:** statystyki w działach, wyniki egzaminów, cel dzienny, seria dni nauki i przycisk ćwiczenia najsłabszego działu.
- **Zapytaj eksperta:** pytania z przepisów ruchu drogowego, na które odpowiada Azure OpenAI z kontekstem z bazy pytań. Bez AI bot pokazuje pasujące pytania z bazy.
- **Zgłoś błąd w pytaniu:** krótki opis od użytkownika trafia do bazy do sprawdzenia.
- **Wiele kanałów:** Web Chat, Teams, Facebook Messenger, Telegram, Slack, SMS. Bot sam dopasowuje odpowiedzi do możliwości kanału.
- **Polityka prywatności i regulamin** jako strony aplikacji (`/prywatnosc`, `/regulamin`).

Każda funkcja działa także bez Azure OpenAI: wtedy wyjaśnienia pochodzą z bazy pytań.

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

Te same testy uruchamia CI na GitHubie ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) na Linuksie z Pythonem 3.11 i na Windows.

## Dokumentacja kodu

Opis architektury, konfiguracji usług Azure i decyzji projektowych: [bot/README.md](bot/README.md).
