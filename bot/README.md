# PrawkoBot: kod źródłowy

Chatbot do nauki na egzamin teoretyczny prawa jazdy kat. B, zbudowany na **Bot Framework SDK for Python**. Lokalnie działa w Bot Framework Emulator bez żadnych usług Azure; w Azure korzysta z Azure AI Bot Service, Azure OpenAI, Cosmos DB i Application Insights.

## Szybki start (Bot Framework Emulator)

Python 3.11–3.14 (testy przechodzą na 3.11 i 3.14; App Service używa 3.11).

```bash
cd bot
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py                      # bot nasłuchuje na http://localhost:3978
```

W [Bot Framework Emulator](https://github.com/microsoft/BotFramework-Emulator/releases) wybierz **Open Bot**, wpisz adres `http://localhost:3978/api/messages` i zostaw puste pola Microsoft App ID i hasła. Bot przywita się kartą z menu.

Bez pliku `.env` bot używa pytań z `data/questions.json`, trzyma stan i postępy w pamięci (znikają po restarcie) i pokazuje statyczne wyjaśnienia z bazy. Żeby włączyć usługi Azure, skopiuj `.env.example` do `.env` i uzupełnij odpowiednie zmienne (niżej).

Szybki test wszystkich scenariuszy bez Emulatora i bez sieci:

```bash
python -m tools.smoke_test         # opcja -v wypisuje całą rozmowę
```

## Co potrafi bot

| Funkcja | Gdzie w kodzie |
|---|---|
| Powitanie z informacją o danych i menu jako Adaptive Card | `bot/prawko_bot.py`, `cards/builders.py` |
| Nauka tematyczna: wybór działu, losowe pytania, seria 10 pytań z propozycją kontynuacji | `dialogs/learn_dialog.py` |
| Wynik i wyjaśnienie po każdej odpowiedzi (AI albo statyczne z bazy) | `services/ai_service.py` |
| Egzamin próbny: 20 + 12 pytań, 74 pkt, próg 68, limity czasu, bez powrotu, przerwanie z potwierdzeniem | `dialogs/exam_dialog.py`, `services/scoring_service.py`, `services/question_service.py` |
| Podsumowanie egzaminu z listą błędów i ich przeglądem z wyjaśnieniami | `dialogs/exam_dialog.py` |
| Zapis każdej odpowiedzi i wyniku egzaminu | `services/progress_service.py` |
| „Moje postępy”: statystyki ogólne i w działach, wyniki egzaminów, cel dzienny i seria dni, najsłabszy dział z przyciskiem „Ćwicz” | `services/progress_service.py`, `cards/builders.py` |
| Powtórki rozłożone w czasie (system Leitnera) | `dialogs/review_dialog.py`, `select_due_questions` w `services/progress_service.py` |
| „Zapytaj eksperta” z kontekstem z bazy pytań i limitem pytań na godzinę | `dialogs/expert_dialog.py`, `services/rate_limit.py` |
| „Zgłoś błąd” w pytaniu (nauka, powtórka, przegląd błędów egzaminu) | `dialogs/report_dialog.py`, `services/report_service.py` |
| Rozpoznawanie intencji z tekstu (reguły + opcjonalnie AI) | `services/intent_service.py` |
| Polecenia globalne: pomoc, menu, anuluj/przerwij | `dialogs/main_dialog.py` |
| Odmowa tematów spoza prawa jazdy | prompt systemowy w `services/ai_service.py` |
| Import pytań z JSON/CSV | `tools/import_questions.py` |
| „Wyczyść postępy” z potwierdzeniem | `dialogs/reset_dialog.py` |

Na pytania można odpowiadać przyciskami albo tekstem (`tak`, `nie`, `a`, `b`, `c`). Aktywne są tylko przyciski z ostatniej wiadomości bota: każda karta dostaje identyfikator (`cid`), a kliknięcie w starszą kartę z historii czatu jest ignorowane z komunikatem, więc nie przełącza trybu ani nie zmienia wcześniejszego wyboru (`bot/prawko_bot.py`). Pytanie wpisane w menu (np. „kto ma pierwszeństwo na rondzie?”) trafia od razu do eksperta.

## Struktura

```
bot/
├── app.py                    # aiohttp: /api/messages, /health, /api/token, strona demo, /prywatnosc, /regulamin
├── config.py                 # zmienne środowiskowe + exam_config.json
├── exam_config.json          # parametry egzaminu (liczba pytań, punktacja, próg, czasy, cel dzienny)
├── bot/prawko_bot.py         # ActivityHandler: powitanie, przekazanie do MainDialog
├── dialogs/
│   ├── main_dialog.py        # menu, rozpoznanie intencji, polecenia globalne
│   ├── learn_dialog.py       # nauka tematyczna
│   ├── review_dialog.py      # powtórki (dziedziczy po LearnDialog)
│   ├── exam_dialog.py        # egzamin, podsumowanie, przegląd błędów
│   ├── expert_dialog.py      # Zapytaj eksperta
│   ├── report_dialog.py      # zgłoszenie błędu w pytaniu
│   ├── reset_dialog.py       # usunięcie postępów
│   └── common.py             # kontener serwisów, walidatory promptów
├── services/
│   ├── question_service.py   # cache pytań, losowanie, zestaw egzaminu, wyszukiwanie, walidacja
│   ├── scoring_service.py    # punktacja i limity czasu (czysta logika)
│   ├── progress_service.py   # historia, statystyki, powtórki Leitnera, cel dzienny i seria, pseudonimizacja
│   ├── report_service.py     # zgłoszenia błędów w pytaniach
│   ├── rate_limit.py         # limity żądań: ekspert, wywołania AI, /api/token, zgłoszenia
│   ├── ai_service.py         # Azure OpenAI z limitem czasu i fallbackiem
│   ├── intent_service.py     # reguły słów kluczowych + klasyfikacja AI
│   └── telemetry.py          # Application Insights (OpenTelemetry)
├── repositories/
│   ├── base.py               # interfejsy repozytoriów
│   ├── cosmos_repo.py        # Cosmos DB: questions, users, attempts, reports
│   └── memory_repo.py        # wersja lokalna: plik JSON + pamięć
├── cards/
│   ├── builders.py           # Adaptive Cards 1.3
│   └── channels.py           # dopasowanie wiadomości do kanału (karty / lista / tekst)
├── resources/texts_pl.py     # wszystkie teksty interfejsu po polsku
├── data/questions.json       # próbka 62 pytań
├── static/                   # strona demo z Web Chat, polityka prywatności, regulamin
├── deploy/package.py         # paczka ZIP do wdrożenia w App Service
└── tools/
    ├── import_questions.py   # import JSON/CSV do Cosmos DB
    ├── smoke_test.py         # test dymny wszystkich scenariuszy
    └── api_test.py           # test API przez HTTP (POST /api/messages)
```

Karty są budowane w Pythonie (`cards/builders.py`), a nie z szablonów JSON, bo prawie każda zawiera dane dynamiczne (treść pytania, wynik, statystyki); wynikowy JSON to standardowe Adaptive Cards 1.3.

## Konfiguracja usług Azure

Wszystkie zmienne są opisane w `.env.example`. W App Service ustawia się je jako ustawienia aplikacji, a sekrety jako referencje do Key Vault (`@Microsoft.KeyVault(SecretUri=...)`).

| Usługa | Zmienne | Zachowanie bez nich |
|---|---|---|
| Azure AI Bot Service | `MicrosoftAppType`, `MicrosoftAppId`, `MicrosoftAppPassword`, `MicrosoftAppTenantId` | Brak uwierzytelniania (tylko lokalnie, Emulator) |
| Azure OpenAI | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT`, opcjonalnie `AZURE_OPENAI_API_KEY` | Statyczne wyjaśnienia z bazy, ekspert pokazuje pasujące pytania |
| Cosmos DB | `COSMOS_ENDPOINT`, `COSMOS_KEY`, `COSMOS_DATABASE` | Pytania z pliku, stan, postępy i zgłoszenia w pamięci |
| Application Insights | `APPLICATIONINSIGHTS_CONNECTION_STRING` | Zdarzenia tylko w logach |
| Web Chat (Direct Line) | `DIRECT_LINE_SECRET`, `DIRECT_LINE_ENDPOINT` | `/api/token` zwraca 503 |
| Limity żądań na godzinę | `EXPERT_LIMIT_PER_HOUR` (20), `AI_CALLS_PER_HOUR` (300), `TOKEN_LIMIT_PER_HOUR` (30), `REPORT_LIMIT_PER_HOUR` (10) | Wartości domyślne z nawiasów; 0 wyłącza limit |
| Health-check | `HEALTH_TIMEOUT_SECONDS` (5) | Czas oczekiwania `/health` na Cosmos DB |

Bez `AZURE_OPENAI_API_KEY` aplikacja loguje się do Azure OpenAI przez Managed Identity (w App Service) lub `az login` (lokalnie); tożsamość potrzebuje roli **Cognitive Services OpenAI User**. Bez `COSMOS_KEY` dane (pytania, postępy, zgłoszenia) idą przez Managed Identity z rolą **Cosmos DB Built-in Data Contributor**, ale kontenery trzeba wtedy utworzyć wcześniej, a stan rozmowy zostaje w pamięci, bo `CosmosDbPartitionedStorage` z Bot Framework obsługuje tylko klucz. Najprościej podać klucz Cosmos DB przez Key Vault.

Kontenery Cosmos DB:

| Kontener | Klucz partycji | Zawartość |
|---|---|---|
| `questions` | `/category` | Baza pytań |
| `users` | `/userId` | Profil: liczniki, cel dzienny, seria dni |
| `attempts` | `/userId` | Odpowiedzi i wyniki egzaminów |
| `reports` | `/questionId` | Zgłoszenia błędów w pytaniach (bez identyfikatora użytkownika) |
| `botstate` | tworzy SDK | Stan rozmów |

Import pytań do Cosmos DB (z kluczem tworzy też bazę i kontenery):

```bash
python -m tools.import_questions data/questions.json --dry-run   # tylko walidacja
python -m tools.import_questions data/questions.json --strict    # zapis do COSMOS_ENDPOINT
```

Format CSV opisuje nagłówek pliku `tools/import_questions.py`.

## Uruchomienie w Azure App Service

- **Stos:** Linux, Python 3.11. **Polecenie startowe:** `python -m aiohttp.web -H 0.0.0.0 -P 8000 app:init_func`.
- **Ustawienia aplikacji:** `SCM_DO_BUILD_DURING_DEPLOYMENT=true`, `WEBSITES_PORT=8000` oraz zmienne z tabeli powyżej.
- **Health check:** ścieżka `/health`. Endpoint sprawdza połączenie z Cosmos DB i przy awarii zwraca 503, więc App Service restartuje instancję.
- **Kod:** `python deploy/package.py` tworzy `deploy/app.zip` bez testów i plików `.env`, do wgrania przez ZIP deploy.
- **Strona demo** z Web Chat (`static/index.html`) jest pod adresem głównym aplikacji i pobiera token z `POST /api/token`.
- **Polityka prywatności i regulamin** są pod adresami `/prywatnosc` i `/regulamin` (np. `https://<aplikacja>.azurewebsites.net/prywatnosc`). Te adresy podaje się przy publikacji bota w Teams (manifest aplikacji) i w aplikacji Messengera na Facebooku.

## Decyzje i ograniczenia implementacji

- **Poprawna odpowiedź zawsze z bazy.** Model dostaje klucz w prompcie i tylko go uzasadnia; temperatura jest ograniczona do 0,3, a wejście użytkownika do 500 znaków i oddzielone znacznikami od instrukcji.
- **Działanie bez AI.** Każde wywołanie Azure OpenAI ma limit 8 s; błąd, przekroczenie czasu lub zablokowanie przez filtr treści kończy się statycznym wyjaśnieniem z bazy. Wyjaśnienia AI są cache'owane w pamięci dla pary (pytanie, odpowiedź).
- **Limity żądań (`services/rate_limit.py`).** Strona demo i `/api/token` są publiczne, więc koszty chronią limity w przesuwanym oknie godziny: pytania do eksperta na użytkownika (komunikat z czasem oczekiwania; bez Azure OpenAI limit nie działa, bo nic nie kosztuje), wszystkie wywołania Azure OpenAI razem (po przekroczeniu bot odpowiada jak bez AI), tokeny Web Chat na adres IP (odpowiedź 429 z `Retry-After`) i zgłoszenia błędów na użytkownika. Adres IP to ostatni wpis `X-Forwarded-For` dodany przez serwer pośredniczący App Service. Liczniki są w pamięci jednej instancji: po restarcie zaczynają od zera, a przy kilku instancjach każda liczy osobno.
- **Powtórki metodą Leitnera.** Pudełko każdego pytania wynika z historii odpowiedzi, więc baza nie przechowuje osobnych danych. Błąd przenosi pytanie do pudełka 1 (powtórka od razu); poprawna odpowiedź w terminie przenosi je wyżej, a kolejne powtórki wypadają po 1, 3, 7 i 14 dniach. Poprawna odpowiedź przed terminem (np. w nauce tematycznej) nie przyspiesza awansu. Po poprawnej odpowiedzi w ostatnim pudełku pytanie znika z powtórek. Najpierw idą pytania z niższych pudełek. Dni liczą się według czasu polskiego.
- **Zgłoszenia błędów.** Przycisk „Zgłoś błąd” na karcie z wyjaśnieniem pyta o krótki opis (do 500 znaków) i zapisuje go w kontenerze `reports` z identyfikatorem pytania, działem i trybem, bez identyfikatora użytkownika. Potem nauka toczy się dalej.
- **Cel dzienny i seria dni nauki.** Każda odpowiedź (nauka, powtórka, egzamin) zwiększa licznik dnia w profilu użytkownika (`dayDate`, `dayAnswers`, `streak`), bez dodatkowych zapytań do bazy. Cel ustawia `daily_goal` w `exam_config.json` (domyślnie 20). Dzień zmienia się o północy czasu polskiego (`Europe/Warsaw`, na Windows z pakietu `tzdata`). Seria to liczba kolejnych dni z co najmniej jedną odpowiedzią. Po przekroczeniu celu bot raz gratuluje, a karta postępów pokazuje cel i serię.
- **Najsłabszy dział jednym kliknięciem.** Karta postępów ma przycisk „🎯 Ćwicz: …” (zamiast „Pomoc”, żeby w Teams zmieściło się 6 przycisków). Wpisanie nazwy działu w menu (np. „prędkość”) od razu uruchamia naukę tego działu.
- **Limit czasu w egzaminie.** Rozmowa w czacie nie pozwala botowi przerwać pytania samemu, więc czas jest mierzony od wysłania karty do odpowiedzi. Odpowiedź po czasie (35 s dla pytania podstawowego, 50 s dla specjalistycznego, plus 3 s marginesu na opóźnienia sieci z `time_grace_seconds`) liczy się jako błędna. Karta pokazuje limit, ale nie odlicza go na żywo. Pytanie o przerwanie egzaminu nie zatrzymuje czasu.
- **Przerwany egzamin nie zapisuje niczego.** Odpowiedzi z egzaminu i wynik trafiają do historii dopiero po ukończeniu wszystkich 32 pytań.
- **Stan w Cosmos DB.** Cały stan serii nauki i egzaminu jest w opcjach dialogów, więc restart lub skalowanie App Service nie przerywa egzaminu.
- **Pseudonimizacja.** Identyfikator użytkownika to skrót SHA-256 z kanału, identyfikatora z kanału i soli `USER_ID_SALT`. Bot nie zapisuje imienia ani adresu e-mail.
- **Różne kanały (`cards/channels.py`).** Dialogi zawsze budują Adaptive Cards, a przed wysłaniem każda wiadomość jest dopasowywana do kanału rozmowy (`channelId`):

  | Kanał | Co dostaje użytkownik |
  |---|---|
  | Web Chat, Direct Line, Emulator, kanały nieznane | Karty z przyciskami (bez zmian) |
  | Teams (`msteams`) | Karty; gdy przycisków jest więcej niż 6 (wybór działu), działy są na liście rozwijanej z przyciskiem „Wybierz” |
  | Facebook (`facebook`), Telegram (`telegram`) | Tekst + szybkie odpowiedzi (Facebook: do 11, napis do 20 znaków, dłuższe nazwy działów skrócone do pełnych słów) |
  | Slack, SMS, e-mail | Sam tekst z podpowiedzią „Napisz: TAK / NIE” |

  Szybka odpowiedź wysyła zwykły tekst („TAK”, „Dalej”, „Znaki drogowe”), który bot rozumie tak samo jak kliknięcie przycisku. Nowy kanał wymaga tylko wpisu w `PROFILES` w `cards/channels.py`; teksty poleceń są w `TEXT_COMMANDS` w `resources/texts_pl.py`. Limity kanałów pochodzą z [tabeli Azure AI Bot Service](https://learn.microsoft.com/azure/bot-service/bot-service-channels-reference).
- **Baza pytań** to próbka 62 pytań (36 podstawowych i 26 specjalistycznych, z zapasem do losowania zestawów egzaminu). Podstawy prawne podano na poziomie artykułu ustawy lub rozporządzenia.

## Testy

```powershell
pip install -r requirements-dev.txt
python -m pytest                 # testy jednostkowe, dialogowe i HTTP
python -m tools.smoke_test       # wszystkie scenariusze rozmowy
```
