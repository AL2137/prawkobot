# PrawkoBot: kod źródłowy (dokument 02)

Chatbot do nauki na egzamin teoretyczny prawa jazdy kat. B, zbudowany na **Bot Framework SDK for Python** zgodnie z wymaganiami i architekturą z [01-wymagania-i-architektura.md](../01-wymagania-i-architektura.md). Lokalnie działa w Bot Framework Emulator bez żadnych usług Azure; w Azure korzysta z Azure AI Bot Service, Azure OpenAI, Cosmos DB i Application Insights.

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

| Funkcja | Wymaganie | Gdzie w kodzie |
|---|---|---|
| Powitanie z informacją o danych i menu jako Adaptive Card | FR-01 | `bot/prawko_bot.py`, `cards/builders.py` |
| Nauka tematyczna: wybór działu, losowe pytania, seria 10 pytań z propozycją kontynuacji | FR-02, FR-03, US-01 | `dialogs/learn_dialog.py` |
| Wynik i wyjaśnienie po każdej odpowiedzi (AI albo statyczne z bazy) | FR-04, US-02 | `services/ai_service.py` |
| Egzamin próbny: 20 + 12 pytań, 74 pkt, próg 68, limity czasu, bez powrotu, przerwanie z potwierdzeniem | FR-05, US-03, UC2 | `dialogs/exam_dialog.py`, `services/scoring_service.py`, `services/question_service.py` |
| Podsumowanie egzaminu z listą błędów i ich przeglądem z wyjaśnieniami | FR-06 | `dialogs/exam_dialog.py` |
| Zapis każdej odpowiedzi i wyniku egzaminu | FR-07 | `services/progress_service.py` |
| „Moje postępy”: statystyki ogólne, w działach, wyniki egzaminów, cel dzienny i seria dni, najsłabszy dział z przyciskiem „Ćwicz” | FR-08 | `services/progress_service.py`, `cards/builders.py` |
| Powtórka słabych stron | FR-09 | `dialogs/review_dialog.py`, `select_weak_questions` |
| „Zapytaj eksperta” z kontekstem z bazy pytań i limitem pytań na godzinę | FR-10, US-05, Z-2 | `dialogs/expert_dialog.py`, `services/rate_limit.py` |
| Rozpoznawanie intencji z tekstu (reguły + opcjonalnie AI) | FR-11 | `services/intent_service.py` |
| Polecenia globalne: pomoc, menu, anuluj/przerwij | FR-12 | `dialogs/main_dialog.py` |
| Odmowa tematów spoza prawa jazdy | FR-13, NFR-09 | prompt systemowy w `services/ai_service.py` |
| Import pytań z JSON/CSV | FR-14, US-06 | `tools/import_questions.py` |
| „Wyczyść postępy” z potwierdzeniem | FR-15, NFR-08 | `dialogs/reset_dialog.py` |

Na pytania można odpowiadać przyciskami albo tekstem (`tak`, `nie`, `a`, `b`, `c`). Aktywne są tylko przyciski z ostatniej wiadomości bota: każda karta dostaje identyfikator (`cid`), a kliknięcie w starszą kartę z historii czatu jest ignorowane z komunikatem, więc nie przełącza trybu ani nie zmienia wcześniejszego wyboru (`bot/prawko_bot.py`). Pytanie wpisane w menu (np. „kto ma pierwszeństwo na rondzie?”) trafia od razu do eksperta.

## Struktura

```
bot/
├── app.py                    # aiohttp: /api/messages, /health, /api/token, opcjonalnie strona demo
├── config.py                 # zmienne środowiskowe + exam_config.json
├── exam_config.json          # parametry egzaminu (liczba pytań, punktacja, próg, czasy)
├── bot/prawko_bot.py         # ActivityHandler: powitanie, przekazanie do MainDialog
├── dialogs/
│   ├── main_dialog.py        # menu, rozpoznanie intencji, polecenia globalne
│   ├── learn_dialog.py       # nauka tematyczna
│   ├── review_dialog.py      # powtórka słabych stron (dziedziczy po LearnDialog)
│   ├── exam_dialog.py        # egzamin, podsumowanie, przegląd błędów
│   ├── expert_dialog.py      # Zapytaj eksperta
│   ├── reset_dialog.py       # usunięcie postępów
│   └── common.py             # kontener serwisów, walidatory promptów
├── services/
│   ├── question_service.py   # cache pytań, losowanie, zestaw egzaminu, wyszukiwanie, walidacja
│   ├── scoring_service.py    # punktacja i limity czasu (czysta logika)
│   ├── progress_service.py   # historia, statystyki, słabe strony, cel dzienny i seria, pseudonimizacja
│   ├── rate_limit.py         # limity żądań: ekspert, wywołania AI, /api/token (Z-2)
│   ├── ai_service.py         # Azure OpenAI z limitem czasu i fallbackiem
│   ├── intent_service.py     # reguły słów kluczowych + klasyfikacja AI
│   └── telemetry.py          # Application Insights (OpenTelemetry)
├── repositories/
│   ├── base.py               # interfejsy repozytoriów
│   ├── cosmos_repo.py        # Cosmos DB: questions, users, attempts
│   └── memory_repo.py        # wersja lokalna: plik JSON + pamięć
├── cards/
│   ├── builders.py           # Adaptive Cards 1.3
│   └── channels.py           # dopasowanie wiadomości do kanału (karty / lista / tekst)
├── resources/texts_pl.py     # wszystkie teksty interfejsu po polsku
├── data/questions.json       # próbka 62 pytań
└── tools/
    ├── import_questions.py   # import JSON/CSV do Cosmos DB
    ├── smoke_test.py         # test dymny wszystkich scenariuszy
    └── api_test.py           # test API przez HTTP (POST /api/messages), patrz 06-test-api-lokalnie.md
```

Dokument 01 zakładał szablony kart w plikach JSON. Karty są budowane w Pythonie (`cards/builders.py`), bo prawie każda zawiera dane dynamiczne (treść pytania, wynik, statystyki); wynikowy JSON to standardowe Adaptive Cards 1.3.

## Konfiguracja usług Azure

Wszystkie zmienne są opisane w `.env.example`. W App Service ustawia się je jako ustawienia aplikacji, a sekrety jako referencje do Key Vault (`@Microsoft.KeyVault(SecretUri=...)`).

| Usługa | Zmienne | Zachowanie bez nich |
|---|---|---|
| Azure AI Bot Service | `MicrosoftAppType`, `MicrosoftAppId`, `MicrosoftAppPassword`, `MicrosoftAppTenantId` | Brak uwierzytelniania (tylko lokalnie, Emulator) |
| Azure OpenAI | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT`, opcjonalnie `AZURE_OPENAI_API_KEY` | Statyczne wyjaśnienia z bazy, ekspert pokazuje pasujące pytania |
| Cosmos DB | `COSMOS_ENDPOINT`, `COSMOS_KEY`, `COSMOS_DATABASE` | Pytania z pliku, stan i postępy w pamięci |
| Application Insights | `APPLICATIONINSIGHTS_CONNECTION_STRING` | Zdarzenia tylko w logach |
| Web Chat (Direct Line) | `DIRECT_LINE_SECRET`, `DIRECT_LINE_ENDPOINT` | `/api/token` zwraca 503 |
| Limity żądań (Z-2) | `EXPERT_LIMIT_PER_HOUR` (20), `AI_CALLS_PER_HOUR` (300), `TOKEN_LIMIT_PER_HOUR` (30) | Wartości domyślne z nawiasów; 0 wyłącza limit |

Bez `AZURE_OPENAI_API_KEY` aplikacja loguje się do Azure OpenAI przez Managed Identity (w App Service) lub `az login` (lokalnie); tożsamość potrzebuje roli **Cognitive Services OpenAI User**. Bez `COSMOS_KEY` dane (pytania, postępy) idą przez Managed Identity z rolą **Cosmos DB Built-in Data Contributor**, ale kontenery trzeba wtedy utworzyć wcześniej, a stan rozmowy zostaje w pamięci, bo `CosmosDbPartitionedStorage` z Bot Framework obsługuje tylko klucz. W wersji projektowej najprościej podać klucz Cosmos DB przez Key Vault.

Import pytań do Cosmos DB (tworzy bazę i kontenery `questions`, `users`, `attempts`; kontener `botstate` tworzy SDK przy pierwszej rozmowie):

```bash
python -m tools.import_questions data/questions.json --dry-run   # tylko walidacja
python -m tools.import_questions data/questions.json             # zapis do COSMOS_ENDPOINT
```

Format CSV opisuje nagłówek pliku `tools/import_questions.py`.

Polecenie startowe w App Service (Linux, Python 3.11):

```bash
python -m aiohttp.web -H 0.0.0.0 -P 8000 app:init_func
```

## Decyzje i ograniczenia implementacji

- **Poprawna odpowiedź zawsze z bazy (ADR-01).** Model dostaje klucz w prompcie i tylko go uzasadnia; temperatura jest ograniczona do 0,3, a wejście użytkownika do 500 znaków i oddzielone znacznikami od instrukcji.
- **Fallback AI (NFR-17).** Każde wywołanie Azure OpenAI ma limit 8 s; błąd, przekroczenie czasu lub zablokowanie przez filtr treści kończy się statycznym wyjaśnieniem z bazy. Wyjaśnienia AI są cache'owane w pamięci dla pary (pytanie, odpowiedź).
- **Limity żądań (Z-2, `services/rate_limit.py`).** Strona demo i `/api/token` są publiczne, więc koszty AI chronią trzy limity w przesuwanym oknie godziny: pytania do eksperta na użytkownika (komunikat z czasem oczekiwania; bez Azure OpenAI limit nie działa, bo nic nie kosztuje), wszystkie wywołania Azure OpenAI razem (po przekroczeniu bot odpowiada jak bez AI) oraz tokeny Web Chat na adres IP (odpowiedź 429 z `Retry-After`). Adres IP to ostatni wpis `X-Forwarded-For` dodany przez serwer pośredniczący App Service. Liczniki są w pamięci jednej instancji: po restarcie zaczynają od zera, a przy skalowaniu na kilka instancji każda liczy osobno. Limity nie zastępują alertu budżetu w subskrypcji.
- **Cel dzienny i seria dni nauki.** Każda odpowiedź (nauka, powtórka, egzamin) zwiększa licznik dnia w profilu użytkownika (`dayDate`, `dayAnswers`, `streak` w kontenerze `users`), bez dodatkowych zapytań do bazy. Cel ustawia `daily_goal` w `exam_config.json` (domyślnie 20). Dzień zmienia się o północy czasu polskiego (`Europe/Warsaw`, na Windows z pakietu `tzdata`). Seria to liczba kolejnych dni z co najmniej jedną odpowiedzią; przerywa ją dzień bez nauki. Po przekroczeniu celu bot raz gratuluje, a karta postępów pokazuje cel i serię.
- **Najsłabszy dział jednym kliknięciem.** Karta postępów ma przycisk „🎯 Ćwicz: …” (zamiast „Pomoc”, żeby w Teams zmieściło się 6 przycisków). Wpisanie nazwy działu w menu (np. „prędkość”) od razu uruchamia naukę tego działu, co obsługuje też skróconą szybką odpowiedź w Messengerze.
- **Limit czasu w egzaminie.** Rozmowa w czacie nie pozwala botowi przerwać pytania samemu, więc czas jest mierzony od wysłania karty do odpowiedzi. Odpowiedź po czasie (35 s dla pytania podstawowego, 50 s dla specjalistycznego, plus 3 s marginesu na opóźnienia sieci z `time_grace_seconds`) liczy się jako błędna. Karta pokazuje limit, ale nie odlicza go na żywo. Pytanie o przerwanie egzaminu nie zatrzymuje czasu: po odpowiedzi „nie” to samo pytanie wraca, a czas liczy się dalej od jego pierwszego pokazania.
- **Przerwany egzamin nie zapisuje niczego.** Odpowiedzi z egzaminu i wynik trafiają do historii dopiero po ukończeniu wszystkich 32 pytań (UC2, scenariusz 4b).
- **Stan w Cosmos DB (ADR-04).** Cały stan serii nauki i egzaminu jest w opcjach dialogów, więc restart lub skalowanie App Service nie przerywa egzaminu.
- **Pseudonimizacja (NFR-08).** Identyfikator użytkownika to skrót SHA-256 z kanału, identyfikatora z kanału i soli `USER_ID_SALT`.
- **Różne kanały (`cards/channels.py`).** Dialogi zawsze budują Adaptive Cards, a przed wysłaniem każda wiadomość jest dopasowywana do kanału rozmowy (`channelId`):

  | Kanał | Co dostaje użytkownik |
  |---|---|
  | Web Chat, Direct Line, Emulator, kanały nieznane | Karty z przyciskami (bez zmian) |
  | Teams (`msteams`) | Karty; gdy przycisków jest więcej niż 6 (wybór działu), działy są na liście rozwijanej z przyciskiem „Wybierz” |
  | Facebook (`facebook`), Telegram (`telegram`) | Tekst + szybkie odpowiedzi (Facebook: do 11, napis do 20 znaków, dłuższe nazwy działów skrócone do pełnych słów) |
  | Slack, SMS, e-mail | Sam tekst z podpowiedzią „Napisz: TAK / NIE” |

  Szybka odpowiedź wysyła zwykły tekst („TAK”, „Dalej”, „Znaki drogowe”), który bot rozumie tak samo jak kliknięcie przycisku. Nowy kanał wymaga tylko wpisu w `PROFILES` w `cards/channels.py`; teksty poleceń są w `TEXT_COMMANDS` w `resources/texts_pl.py`. Limity kanałów pochodzą z [tabeli Azure AI Bot Service](https://learn.microsoft.com/azure/bot-service/bot-service-channels-reference); limit 6 przycisków w Teams i 20 znaków w Messengerze warto sprawdzić przy pierwszym teście w tych kanałach.
- **Baza pytań** to próbka przygotowana na potrzeby projektu (62 pytania: 36 podstawowych i 26 specjalistycznych, z zapasem do losowania zestawów). Podstawy prawne podano na poziomie artykułu ustawy lub rozporządzenia; przed oddaniem projektu warto je zweryfikować z aktualnym tekstem przepisów.

## Testy

```powershell
pip install -r requirements-dev.txt
python -m pytest                 # testy jednostkowe, dialogowe i HTTP
```

## Wdrożenie ręczne na Azure

Skryptów automatycznego wdrożenia nie ma w repozytorium: zasoby tworzymy ręcznie w Azure Portal. Ściągawka ustawień App Service (Linux):

- **Stos:** Python 3.11. **Polecenie startowe:** `python -m aiohttp.web -H 0.0.0.0 -P 8000 app:init_func`.
- **Ustawienia aplikacji:** `SCM_DO_BUILD_DURING_DEPLOYMENT=true`, `WEBSITES_PORT=8000` oraz zmienne z tabeli powyżej (sekrety najlepiej jako referencje do Key Vault: `@Microsoft.KeyVault(SecretUri=…)`).
- **Kod:** `python deploy/package.py` tworzy `deploy/app.zip` bez testów i plików `.env`; paczkę wgrywa się przez ZIP deploy.
- **Pytania w Cosmos DB:** `python -m tools.import_questions data/questions.json --strict` (z ustawionym `COSMOS_ENDPOINT`).

Strona demo z Web Chat (`static/index.html`) jest pod adresem głównym aplikacji i pobiera token z `POST /api/token`.
