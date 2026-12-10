# PrawkoBot: przekazanie projektu (dokument 07)

Dokument dla agenta (lub programisty), który przejmuje projekt bez wcześniejszego kontekstu. Opisuje stan na **5.12.2026**, sposób uruchomienia i testowania oraz znane problemy. Wszystko, co tu napisano, wynika z plików w tym folderze lub zostało sprawdzone poleceniem; miejsca niepewne są oznaczone jako **do sprawdzenia**.

Ten plik **nie** zawiera planu dalszej rozbudowy. Kierunek i kolejne kroki ustala właściciel projektu i przekaże je osobno.

---

## 1. Co to jest

PrawkoBot to chatbot po polsku do nauki na egzamin teoretyczny prawa jazdy kat. B. Zbudowany w Pythonie na **Bot Framework SDK 4.17.1** (`botbuilder-*`), hostowany w **Azure App Service**, podłączony przez **Azure AI Bot Service** (kanał Direct Line / Web Chat, opcjonalnie Teams). Projekt powstał jako projekt zaliczeniowy na konto **Azure for Students**.

Tryby: nauka tematyczna, egzamin próbny (32 pytania, 74 pkt, próg 68), powtórka słabych stron, „Zapytaj eksperta” (Azure OpenAI), moje postępy, reset postępów.

## 2. Mapa plików

| Plik | Zawartość | Kiedy czytać |
|---|---|---|
| `01-wymagania-i-architektura.md` | Wymagania FR/NFR (MoSCoW), dobór usług Azure, ADR-01..06, model danych, ryzyka R-01..06 | Zawsze przed zmianą logiki lub architektury |
| `bot/README.md` | Faktyczny „dokument 02”: opis kodu, struktura, zmienne środowiskowe, decyzje implementacyjne | Przed pracą w kodzie |
| `03-wdrozenie-i-testy.md` | Wdrożenie skryptem na Azure (Windows/PowerShell), testy na żywo, KQL, macierz wymaganie → test, scenariusze akceptacyjne TA-01..19 | Przy wdrożeniu i testach |
| `04-przeglad-bezpieczenstwa.md` | Przegląd bezpieczeństwa wdrożenia, zalecenia Z-1..Z-7 | Przed zmianami w `deploy/` lub `app.py` |
| `05-wdrozenie-reczne-w-portalu.md` | To samo wdrożenie klikane w portalu (11 etapów) | Gdy skrypt zawodzi albo do zrzutów do dokumentacji |
| `06-test-api-lokalnie.md` | Lokalne uruchomienie i test API na Windows | Przy pierwszym uruchomieniu |
| `bot/` | Kod źródłowy | |
| `bot.zip` | Kopia `bot/` (sprawdzone 5.12.2026: identyczna, różni się tylko `.ruff_cache`) | |
| `zrzuty/` | 5 zrzutów Web Chat (powitanie, nauka, ekspert bez AI, egzamin, telefon) | |

Uwaga na numerację: `01` wspomina „dokument 04: dokumentacja Word”, ale plik `04` to przegląd bezpieczeństwa. Dokument Word nie istnieje w tym folderze. „Dokument 02” to `bot/README.md`.

Folder **nie jest repozytorium git** i nie ma CI. Nie ma historii zmian poza datami plików.

## 3. Architektura w skrócie

```
Przeglądarka (static/index.html, Web Chat 4.19.1)
   │  token z POST /api/token (sekret Direct Line zostaje na serwerze)
   ▼
Azure AI Bot Service (F0, Direct Line, opcj. Teams)
   │  Activity + JWT
   ▼
App Service Linux, Python 3.11 (aiohttp, app.py)
   ├─ Azure OpenAI gpt-4.1-mini (wyjaśnienia, ekspert, intencje; fallback do bazy)
   ├─ Cosmos DB serverless: questions, users, attempts (TTL 365 dni), botstate
   ├─ Key Vault (klucz Cosmos, sekret Direct Line, sól pseudonimizacji)
   └─ Application Insights (zdarzenia TurnHandled, OpenAICall, ExamFinished)
Uwierzytelnianie: jedna User-Assigned Managed Identity (MicrosoftAppType=UserAssignedMSI)
```

### Warstwy kodu (`bot/`)

| Katalog | Rola |
|---|---|
| `app.py` | aiohttp: `POST /api/messages`, `GET /health`, `POST /api/token`, `GET /` (strona demo), `/static` |
| `config.py`, `exam_config.json` | Zmienne środowiskowe; parametry egzaminu w JSON (zmiana zasad bez zmiany kodu) |
| `bot/prawko_bot.py` | `ActivityHandler`: powitanie raz na rozmowę, identyfikator karty `cid` (stare przyciski ignorowane) |
| `dialogs/` | `main_dialog` (menu, intencje, polecenia globalne), `learn`, `review` (dziedziczy po learn), `exam`, `expert`, `reset`, `common` |
| `services/` | Czysta logika: `scoring`, `question`, `progress` (statystyki, pseudonimizacja SHA-256 z solą), `ai_service` (limit 8 s, cache, fallback), `intent_service` (reguły + AI), `telemetry` |
| `repositories/` | Interfejs `base.py`; `cosmos_repo.py` (Azure) i `memory_repo.py` (lokalnie, plik JSON + RAM) |
| `cards/builders.py` | Adaptive Cards 1.3 budowane w Pythonie |
| `resources/texts_pl.py` | Wszystkie teksty interfejsu |
| `data/questions.json` | Próbka 62 pytań |
| `tools/` | `import_questions` (JSON/CSV → Cosmos), `smoke_test`, `api_test` |
| `deploy/` | `main.bicep`, `deploy.ps1`, `cleanup.ps1`, `package.py` |
| `tests/` | pytest: jednostkowe, dialogowe (TestAdapter), HTTP; `tests/live/` wymaga Azure |

### Zasady, których nie wolno złamać bez decyzji właściciela

- **ADR-01:** poprawna odpowiedź zawsze z bazy, model AI tylko ją uzasadnia. Temperatura ≤ 0,3.
- **ADR-04:** stan rozmowy (seria nauki, egzamin) w opcjach dialogów i w Cosmos `botstate`, żeby restart App Service nie przerywał egzaminu.
- **NFR-17:** każda funkcja musi działać bez Azure OpenAI (fallback do `staticExplanation`).
- **NFR-08:** w bazie tylko pseudonimowy identyfikator, żadnych imion ani e-maili.
- Przerwany egzamin nie zapisuje niczego (UC2 4b).
- Bot ma też działać całkowicie lokalnie bez Azure (repozytorium w pamięci, statyczne wyjaśnienia).

### Baza pytań (stan zmierzony)

62 pytania: 36 podstawowych (TAK/NIE: 18×3 pkt, 10×2, 8×1) i 26 specjalistycznych (A/B/C: 12×3, 8×2, 6×1). Działy: bezpieczenstwo 10, znaki 10, pierwszenstwo 9, manewry 9, zatrzymanie_postoj 7, predkosc 6, pierwsza_pomoc 6, oswietlenie 5. **Żadne pytanie nie ma obrazka** (`media` puste we wszystkich), choć karta obsługuje `media.url` i `altText`. Podstawy prawne podane na poziomie artykułu, nie zweryfikowane z aktualnym tekstem przepisów. To próbka własna, nie oficjalna baza (ryzyko R-04: prawa do oficjalnej bazy).

---

## 4. Uruchomienie i testy lokalnie

### 4.1. Wynik weryfikacji przy przekazaniu

Sprawdzone 5.12.2026 na kopii `bot.zip` w kontenerze Linux, Python 3.13:

```
python -m pytest        → 137 passed, 11 skipped (pominięte = tests/live), 9 ostrzeżeń aiohttp
ruff check .            → All checks passed!
python -m tools.smoke_test → SMOKE OK
```

Wcześniej (dokument 03) to samo przechodziło na Pythonie 3.11 i 3.14. Polecenia specyficzne dla Windows nie były nigdy uruchamiane przez autora; poniższe pułapki pochodzą z faktycznych problemów użytkownika.

### 4.2. Windows: kolejność kroków i pułapki

Wszystkie polecenia wykonuje się w katalogu **`bot`** (tam jest `app.py`, a `python -m tools.…` i `pytest` zakładają ten katalog jako bieżący). Uruchomienie z `chatbot-prawo-jazdy` daje `No module named tools` / brak testów.

**PowerShell:**
```powershell
cd ścieżka\do\chatbot-prawo-jazdy\bot
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass   # w KAŻDYM nowym oknie
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
```

**Wiersz polecenia (cmd)**: `Set-ExecutionPolicy` i `Activate.ps1` tu nie działają. Zamiast nich:
```bat
cd ścieżka\do\chatbot-prawo-jazdy\bot
python -m venv .venv
.venv\Scripts\activate.bat
pip install -r requirements-dev.txt
```

Najczęstsze problemy:

| Objaw | Przyczyna | Rozwiązanie |
|---|---|---|
| `Activate.ps1 cannot be loaded` | Polityka skryptów Windows | `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` w tym oknie |
| `No module named pytest` / brak pakietów | `.venv` nieaktywne (brak `(.venv)` na początku linii) albo pomylone polecenia cmd i PowerShell | Aktywuj właściwym poleceniem dla powłoki, potem `pip install -r requirements-dev.txt` |
| `No module named tools` / `app.py` nie znaleziony | Zły katalog | `cd …\bot` |
| **HTTP 401** na `/api/messages`, Emulator nie dostaje odpowiedzi | W `bot\.env` jest `MicrosoftAppId` (plik z `deploy.ps1 -WriteEnv`) | **Zmień nazwę `.env` na np. `.env.azure`** na czas pracy lokalnej i uruchom bota ponownie. Z `.env` bot też pisałby do produkcyjnego Cosmos DB |
| Port 3979 zajęty | Poprzedni `api_test` nadal działa | Zamknij okno, spróbuj ponownie |
| „Ten przycisk pochodzi ze starszej wiadomości” | Stan w pamięci zniknął po restarcie bota | Napisz „menu” |

Bez pliku `.env` bot działa w pełni lokalnie: pytania z `data/questions.json`, stan w RAM, statyczne wyjaśnienia, `/health` zwraca `"storage": "memory", "ai": "static"`.

### 4.3. Testy

```powershell
python -m pytest                       # 137 passed, 11 skipped, ok. 2 s
python -m pytest tests\test_app.py -v  # tylko endpointy HTTP
python -m pytest --cov=services --cov=dialogs --cov=repositories --cov-report=term
ruff check .
python -m tools.smoke_test             # -v wypisuje całą rozmowę
```

Pokrycie (dokument 03): 90% całości, 95% bez `cosmos_repo.py` (0% offline, pokrywa go tylko test na żywo).

### 4.4. Ręczny test: dwa okna

1. Okno 1 (aktywne `.venv`, katalog `bot`): `python app.py` → nasłuch na `http://localhost:3978`. Zostaw otwarte.
2. Okno 2 (też aktywuj `.venv` i `cd bot`): `python -m tools.api_test` (opcje `-v`, `--text "…"`). Oczekiwane: `/health` 200, `/api/token` **503 (poprawne lokalnie)**, każde `/api/messages` 201, na końcu „Gotowe. Wszystkie wywołania API przeszły.”

Postman / `Invoke-RestMethod` na `/api/messages` nie pokażą odpowiedzi bota: bot odsyła je osobnymi żądaniami na `serviceUrl`. `api_test.py` stawia na porcie 3979 serwer udający kanał.

### 4.5. Bot Framework Emulator

Instalator `BotFramework-Emulator-*-windows-setup.exe` z [github.com/microsoft/BotFramework-Emulator/releases](https://github.com/microsoft/BotFramework-Emulator/releases). **Open Bot** → `http://localhost:3978/api/messages` → App ID i hasło **puste** → Connect. Zakładka Inspector pokazuje JSON aktywności. Jeśli Emulator nie łączy się lub dostaje 401, prawie zawsze winny jest `.env` (patrz 4.2).

Uwaga: Emulator, tak jak SDK, jest zarchiwizowany przez Microsoft (rozdz. 6.1). Nadal działa, ale nie będzie poprawek.

---

## 5. Wdrożenie na Azure (stan)

- Skrypt: `.\deploy\deploy.ps1 -WriteEnv` (ok. 15 min, idempotentny; opcje `-SkipInfrastructure`, `-SkipImport`, `-SkipCode`, `-NoOpenAI`, `-AppServiceSku F1`, `-EnableTeams`, `-BudgetAmount/-BudgetEmail`, `-Location`, `-OpenAiLocation`). Szczegóły w dokumencie 03, rozdz. 4.
- Ręcznie: dokument 05.
- Usuwanie: `.\deploy\cleanup.ps1 -ResourceGroup rg-prawkobot` (nieodwracalne, czyści też kosz Key Vault i OpenAI).
- Sprawdzenie: `GET /health` → `status: ok, storage: cosmos, ai: azure-openai, telemetry: True`.

Co zostało sprawdzone bez Azure: Bicep kompiluje się (CLI 0.48), `deploy.ps1` przeszedł z atrapą Azure CLI, Web Chat przeszedł rozmowę przez atrapę Direct Line.

**Nie wiadomo z plików, czy właściciel faktycznie wdrożył bota na Azure** i czy coś z tego działa. Testy `tests/live` (11 testów) i scenariusze akceptacyjne TA-01..TA-19 w dokumencie 03 mają pustą kolumnę „Wynik”. Zapytaj właściciela, zanim założysz, że środowisko w chmurze istnieje.

Testy na żywo (po wdrożeniu, z `.env` od `-WriteEnv`):
```powershell
$env:RUN_LIVE_TESTS = "1"
python -m pytest tests/live -v -s
Remove-Item Env:RUN_LIVE_TESTS
```
Uruchamiaj tylko katalog `tests/live`; pełny zestaw z `RUN_LIVE_TESTS=1` łamie testy offline.

---

## 6. Znane problemy i ustalenia

### 6.1. Ważne zmiany na zewnątrz (zweryfikowane 5.12.2026)

| Temat | Stan | Wpływ |
|---|---|---|
| **Bot Framework SDK i Emulator zarchiwizowane** | Microsoft: repozytoria SDK i Emulatora są zarchiwizowane, nieutrzymywane; zgłoszenia wsparcia nie są obsługiwane od **31.12.2025**. Następca: **Microsoft 365 Agents SDK** (Python: `microsoft-agents-hosting-core`, `microsoft-agents-hosting-aiohttp`, `microsoft-agents-storage-cosmos`, `microsoft-agents-authentication-msal`). [resources-support](https://learn.microsoft.com/en-us/bot-framework/resources-support), [migracja Python](https://learn.microsoft.com/microsoft-365/agents-sdk/bf-migration-python) | To ryzyko R-01 z dokumentu 01, które się zmaterializowało. Bot nadal działa z Azure AI Bot Service. Przewodnik migracji **nie wspomina o bibliotece dialogów** (`botbuilder-dialogs`, na której stoją wszystkie `dialogs/`): **do sprawdzenia**, czy Agents SDK dla Pythona ma jej odpowiednik. Logika domenowa w `services/` nie zależy od SDK |
| **gpt-4.1-mini (2025-04-14)** | Wycofanie ofert Global Standard / Data Zone Standard: **14.04.2027**; wdrożenia Global Standard są automatycznie aktualizowane. Microsoft nie podaje na stronie następcy dla tego modelu. [model-retirements](https://learn.microsoft.com/en-us/azure/ai-services/openai/concepts/model-retirements) | Skrypt domyślnie używa `GlobalStandard` (OK). Rada z dokumentu 03 „spróbuj `-OpenAiDeploymentSku Standard`” może już nie działać, bo regionalne Standard dla tego modelu są wycofane. Nazwa modelu jest tylko w konfiguracji (`AZURE_OPENAI_DEPLOYMENT`, Bicep) |
| `gpt-4o-mini` | Wycofany 1.10.2026 (dokument 03) | Dokument 01 nadal o nim mówi; aktualny jest 03 |
| `AZURE_OPENAI_API_VERSION=2024-10-21` | Ustawione w `config.py` i `.env.example` | **Do sprawdzenia**, czy ta wersja API nadal jest wspierana |

### 6.2. Przegląd bezpieczeństwa (dokument 04): status zaleceń

Werdykt przeglądu: bezpieczne do uruchomienia na Azure for Students, nic blokującego.

| # | Zalecenie | Status |
|---|---|---|
| Z-1 | Usunąć zasoby po ocenie / użyć F1 (B1 ≈ 13 USD/mies. stale) | Operacyjne, zależy od właściciela |
| Z-2 | Strona demo i `/api/token` publiczne, bez logowania; „Zapytaj eksperta” zużywa Azure OpenAI na koszt właściciela | **Otwarte.** Brak limitu żądań (rate limiting) i logowania użytkowników |
| Z-3 | Budżet z alertem domyślnie wyłączony | Otwarte (opcja `-BudgetAmount`) |
| Z-4 | `.env.bak` w paczce ZIP | **Naprawione**: `deploy/package.py` pomija wszystkie `.env*` poza `.env.example` (sprawdzone w kodzie), jest test `tests/test_package.py` |
| Z-5 | `-WriteEnv` zapisuje lokalnie klucz główny Cosmos DB i klucz OpenAI | Operacyjne: nie wysyłać folderu `bot` z `.env`/`.env.bak` |
| Z-6 | `Invoke-Az` w `deploy.ps1` (linia ~59) wypisuje w wyjątku wszystkie argumenty, w tym `DIRECT_LINE_SECRET=…` | **Otwarte**, kod niezmieniony |
| Z-7 | `cleanup.ps1` nieodwracalny | Informacyjne |

Pozostałe uwagi z przeglądu: brak SRI dla skryptu Web Chat z CDN; Direct Line bez „enhanced authentication” (identyfikatory użytkowników to losowe UUID); Cosmos/Key Vault/OpenAI z publicznym endpointem (świadomy kompromis).

### 6.3. Ograniczenia funkcjonalne (z README i dokumentu 03)

- Limit czasu w egzaminie mierzony od wysłania karty do odpowiedzi; karta nie odlicza na żywo, a bot nie przerywa pytania sam.
- W trybie „Zapytaj eksperta” słowo „egzamin” jest traktowane jako pytanie, nie zmiana trybu (trzeba „menu”).
- Bardzo szybkie kliknięcie nowej karty (milisekundy) bywa uznane za starą kartę. Widoczne tylko w testach automatycznych.
- Teams pokazuje do 6 akcji na karcie, a wybór działu ma 9 przycisków; w Teams część działów trzeba wpisać.
- Cache wyjaśnień AI jest w pamięci procesu (ginie przy restarcie, nie jest współdzielony między instancjami).
- Bez `COSMOS_KEY` (tylko Managed Identity) stan rozmowy zostaje w pamięci, bo `CosmosDbPartitionedStorage` z Bot Framework obsługuje tylko klucz.
- Brak obrazków w bazie pytań i brak Blob Storage w `main.bicep` (dokument 01 go przewidywał).

### 6.4. Czego nie zrobiono (z planu testów)

- Test obciążeniowy 50 rozmów (NFR-04): brak skryptu.
- Test użyteczności SUS (NFR-11): wymaga ludzi.
- Ręczne scenariusze TA-01..19 i testy `tests/live`: brak zapisanych wyników.
- Ręczna ocena 30 wyjaśnień AI (NFR-10): brak wyników.
- 9 ostrzeżeń `aiohttp` w testach (`app["services"] = …` zamiast `web.AppKey`): niegroźne, do uporządkowania.

---

## 7. Zasady pracy dla agenta

- Pracuj w kopii lub w repozytorium git; folder projektu jest współdzielony i nie ma historii zmian. Po zmianach w `bot/` odśwież `bot.zip` (np. `python deploy/package.py` tworzy paczkę dla App Service, ale `bot.zip` w folderze projektu to kopia całego kodu z testami, nie paczka wdrożeniowa).
- Po każdej zmianie: `python -m pytest`, `ruff check .`, `python -m tools.smoke_test`. Utrzymaj 137+ testów zielonych i pokrycie logiki ≥ 70% (NFR-13).
- Teksty dla użytkownika dodawaj tylko w `resources/texts_pl.py`.
- Nowa usługa zewnętrzna: najpierw interfejs w `repositories/base.py` lub serwis z fallbackiem, żeby bot dalej działał lokalnie bez Azure.
- Nic na Azure (wdrożenie, `cleanup.ps1`, zmiana ustawień aplikacji) bez zgody właściciela; to jego subskrypcja i kredyt.
- Polecenia dla właściciela pisz pod **Windows**, z rozróżnieniem PowerShell i cmd, i zawsze z `cd …\bot`.
- Dokumentacja projektu jest po polsku.
