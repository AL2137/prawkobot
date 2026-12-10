"""Teksty interfejsu w języku polskim (NFR-18). Wszystkie komunikaty bota są w tym pliku."""

BOT_NAME = "PrawkoBot"

CATEGORY_NAMES = {
    "znaki": "Znaki drogowe",
    "pierwszenstwo": "Pierwszeństwo przejazdu",
    "predkosc": "Prędkość",
    "manewry": "Manewry i wyprzedzanie",
    "zatrzymanie_postoj": "Zatrzymanie i postój",
    "oswietlenie": "Oświetlenie pojazdu",
    "bezpieczenstwo": "Bezpieczeństwo i trzeźwość",
    "pierwsza_pomoc": "Pierwsza pomoc",
}

TYPE_NAMES = {"basic": "podstawowe", "specialist": "specjalistyczne"}


def category_name(category_id: str) -> str:
    return CATEGORY_NAMES.get(category_id, category_id.replace("_", " ").capitalize())


# --- Powitanie i menu (FR-01) ---
WELCOME_TITLE = "Cześć! Jestem PrawkoBot 🚗"
WELCOME_TEXT = (
    "Pomogę Ci przygotować się do egzaminu teoretycznego na prawo jazdy kategorii B. "
    "Możesz uczyć się tematycznie, rozwiązać egzamin próbny albo zapytać mnie o przepisy."
)
PRIVACY_NOTICE = (
    "Zapisuję wyłącznie pseudonimowy identyfikator i Twoje odpowiedzi, żeby liczyć postępy. "
    "Nie przechowuję imienia ani adresu e-mail. Dane usuniesz poleceniem „wyczyść postępy”."
)
MENU_TITLE = "Co robimy?"
MENU_PROMPT_TEXT = "Wybierz tryb z menu albo napisz, co chcesz zrobić."

MENU_LEARN = "📚 Nauka tematyczna"
MENU_EXAM = "📝 Egzamin próbny"
MENU_REVIEW = "🔁 Powtórka słabych stron"
MENU_EXPERT = "💬 Zapytaj eksperta"
MENU_PROGRESS = "📊 Moje postępy"
MENU_HELP = "❓ Pomoc"

HELP_TEXT = (
    "**Jak ze mną rozmawiać**\n\n"
    "- **Nauka tematyczna**: wybierasz dział, a ja zadaję pytania i wyjaśniam odpowiedzi.\n"
    "- **Egzamin próbny**: 32 pytania (20 podstawowych i 12 specjalistycznych), "
    "maksymalnie 74 pkt, zdajesz od 68 pkt. Każde pytanie ma limit czasu.\n"
    "- **Powtórka słabych stron**: pytania, na które najczęściej odpowiadasz źle.\n"
    "- **Zapytaj eksperta**: zadaj pytanie o przepisy, np. „kto ma pierwszeństwo na rondzie?”.\n"
    "- **Moje postępy**: statystyki i wyniki egzaminów.\n\n"
    "Polecenia działające zawsze: **pomoc**, **menu**, **anuluj**. "
    "Na pytania możesz odpowiadać przyciskami albo pisząc TAK/NIE lub A/B/C. "
    "Postępy usuniesz poleceniem **wyczyść postępy**."
)
HELP_DURING_EXAM = "Egzamin trwa i czas na odpowiedź biegnie. Aby przerwać, napisz „przerwij”."

NOT_UNDERSTOOD = "Nie do końca rozumiem. Wybierz opcję z menu albo napisz np. „egzamin”, „nauka” lub „pomoc”."
CANCELLED = "Przerwano. Wracamy do menu."

# --- Wspólne przyciski ---
BTN_NEXT = "Dalej ➡️"
BTN_MENU = "Menu"
BTN_CONTINUE = "Kontynuuj"
BTN_YES = "Tak"
BTN_NO = "Nie"
BTN_CHOOSE = "Wybierz"

# --- Kanały bez kart (Facebook, Telegram, Slack, SMS): cards/channels.py ---
# Tekst, który wysyła szybka odpowiedź zamiast przycisku karty. Bot rozumie te słowa
# tak samo jak kliknięcie przycisku (reguły intencji, polecenia globalne, walidatory).
TEXT_COMMANDS = {
    "learn": "Nauka",
    "exam": "Egzamin",
    "review": "Powtórka",
    "expert": "Zapytaj eksperta",
    "progress": "Moje postępy",
    "help": "Pomoc",
    "menu": "Menu",
    "next": "Dalej",
    "continue": "Kontynuuj",
    "mistakes": "Przejrzyj błędy",
    "report": "Zgłoś błąd",
}
TEXT_OPTIONS_HINT = "Napisz: {options}"

# --- Pytania i odpowiedzi (FR-03, FR-04) ---
ANSWER_CORRECT = "✅ Dobrze!"
ANSWER_WRONG = "❌ Niestety, źle."
ANSWER_YOURS = "Twoja odpowiedź: {answer}"
ANSWER_RIGHT = "Poprawna odpowiedź: {answer}"
ANSWER_NONE = "brak odpowiedzi"
LEGAL_BASIS = "Podstawa prawna: {basis}"
EXPLANATION_STATIC_NOTE = "Wyjaśnienie z bazy pytań."
EXPLANATION_AI_NOTE = "Wyjaśnienie wygenerowane przez AI na podstawie klucza odpowiedzi."
CHOOSE_ANSWER_BASIC = "Odpowiedz TAK albo NIE (przyciskiem lub wpisując odpowiedź)."
CHOOSE_ANSWER_SPECIALIST = "Odpowiedz A, B albo C (przyciskiem lub wpisując literę)."
STALE_BUTTON = (
    "Ten przycisk pochodzi ze starszej wiadomości i jest już nieaktywny. "
    "Użyj przycisków z najnowszej wiadomości albo napisz „menu”."
)
STALE_CARD = "Ten przycisk dotyczy wcześniejszego pytania. Odpowiedz na bieżące pytanie powyżej."
CHOOSE_NEXT = "Kliknij „Dalej”, aby przejść do kolejnego pytania, albo „Menu”, aby wrócić."

# --- Nauka tematyczna (FR-02, US-01) ---
CHOOSE_CATEGORY_TITLE = "Wybierz dział"
CHOOSE_CATEGORY_TEXT = "Z którego działu chcesz rozwiązywać pytania?"
CATEGORY_UNKNOWN = "Nie znam takiego działu. Wybierz jeden z przycisków."
CATEGORY_COUNT = "{name} ({count})"
LEARN_HEADER = "{category} · pytanie {n}"
LEARN_NO_QUESTIONS = "W tym dziale nie ma jeszcze pytań. Wybierz inny dział."
LEARN_BATCH_DONE_TITLE = "Seria ukończona 🎯"
LEARN_BATCH_DONE_TEXT = "Masz {correct} z {total} poprawnych odpowiedzi w tej serii. Kontynuujesz?"
LEARN_ALL_ASKED = "Wszystkie pytania z tego działu pojawiły się już w tej sesji. Zaczynam od nowa w losowej kolejności."

# --- Powtórka (FR-09) ---
REVIEW_HEADER = "Powtórka · {category} · {n}/{total}"
REVIEW_EMPTY = (
    "Nie mam jeszcze czego powtarzać: nie masz pytań z błędną odpowiedzią. "
    "Rozwiąż kilka pytań w nauce tematycznej albo egzamin próbny."
)
REVIEW_INTRO = (
    "Liczba pytań do powtórki: {count}. Świeże błędy wracają od razu, "
    "a pytania, które już umiesz, coraz rzadziej (po 1, 3, 7 i 14 dniach). Do dzieła!"
)
REVIEW_DONE_TEXT = (
    "Poprawnie: {correct} z {total}. Dobrze rozwiązane pytania wrócą za kilka dni, "
    "a po pięciu poprawnych powtórkach znikną z listy."
)
REVIEW_NOTHING_DUE = "Na dziś nie masz nic do powtórki 👍 Kolejne pytania wrócą {when}."
REVIEW_WHEN_TOMORROW = "jutro"
REVIEW_WHEN_DAYS = "za {days} dni"

# --- Zgłoszenie błędu w pytaniu ---
BTN_REPORT = "Zgłoś błąd"
REPORT_ASK = (
    "Co jest nie tak z tym pytaniem? Opisz krótko, np. „zła poprawna odpowiedź”, „literówka”, "
    "„nieaktualny przepis”. Napisz „anuluj”, jeśli się rozmyślisz."
)
REPORT_THANKS = "Dziękuję! Zgłoszenie zapisane, sprawdzimy to pytanie."
REPORT_LIMITED = "Wykorzystano limit zgłoszeń na godzinę. Spróbuj ponownie za {minutes} min."

# --- Egzamin (FR-05, FR-06, US-03) ---
EXAM_INTRO = (
    "**Egzamin próbny**. Liczba pytań: {total} ({basic} podstawowych i {specialist} specjalistycznych), "
    "maksymalnie {max_score} pkt, próg zaliczenia {threshold} pkt. "
    "Nie można wrócić do poprzedniego pytania, a odpowiedź po czasie liczy się jako błędna. "
    "Powodzenia!"
)
EXAM_HEADER = "Egzamin · pytanie {n}/{total} · {points} pkt"
EXAM_TIME_LIMIT = "⏱️ Limit czasu: {seconds} s"
EXAM_NOT_ENOUGH = (
    "W bazie brakuje pytań, żeby ułożyć pełny zestaw egzaminacyjny ({details}). "
    "Spróbuj nauki tematycznej albo poproś administratora o import pytań."
)
EXAM_TIMEOUT_NOTE = "⏱️ Czas minął, odpowiedź liczy się jako błędna."
EXAM_CONFIRM_ABORT = "Czy na pewno chcesz przerwać egzamin? Wynik nie zostanie zapisany."
EXAM_ABORTED = "Egzamin przerwany, wynik nie został zapisany."
EXAM_RESUMED = "Kontynuujemy egzamin."
EXAM_RESULT_TITLE_PASSED = "Wynik: ZDANY 🎉"
EXAM_RESULT_TITLE_FAILED = "Wynik: NIEZDANY"
EXAM_RESULT_SCORE = "Wynik: {score} z {max_score} pkt (próg zaliczenia {threshold} pkt)."
EXAM_RESULT_ERRORS = "Błędne odpowiedzi: {wrong} z {total}, w tym {timeouts} po czasie."
EXAM_RESULT_WRONG_LIST = "Pytania z błędami:"
EXAM_RESULT_NO_ERRORS = "Bezbłędnie! Wszystkie odpowiedzi poprawne."
BTN_SHOW_MISTAKES = "Przejrzyj błędy"
MISTAKE_HEADER = "Błąd {n}/{total} · {points} pkt"
MISTAKES_DONE = "To wszystkie błędy z tego egzaminu."

# --- Postępy (FR-08) ---
PROGRESS_TITLE = "📊 Twoje postępy"
PROGRESS_EMPTY = "Nie masz jeszcze żadnych odpowiedzi. Zacznij od nauki tematycznej albo egzaminu próbnego."
PROGRESS_OVERALL = "Odpowiedzi: {answers}, poprawnych: {pct}% ({distinct} różnych pytań)."
PROGRESS_EXAMS = (
    "Egzaminy próbne: {count} (zdane: {passed}), "
    "najlepszy wynik {best}/{max_score} pkt, ostatni {last}/{max_score} pkt."
)
PROGRESS_NO_EXAMS = "Nie masz jeszcze żadnego egzaminu próbnego."
PROGRESS_CATEGORY_HEADER = "Wyniki w działach"
PROGRESS_CATEGORY_ROW = "{pct}% ({correct}/{answers})"
PROGRESS_WEAKEST = "Najsłabszy dział: {name}. Warto go powtórzyć."
PROGRESS_DAILY = "🎯 Cel na dziś: {today}/{goal} pytań."
PROGRESS_DAILY_DONE = "🎯 Cel na dziś osiągnięty: {today}/{goal} pytań ✅"
PROGRESS_STREAK = "🔥 Seria dni nauki z rzędu: {streak}."
PROGRESS_STREAK_NONE = "Odpowiedz dziś choć na jedno pytanie, żeby zacząć serię dni nauki."
DAILY_GOAL_REACHED = "🎯 Cel na dziś osiągnięty: {goal} pytań! 🔥 Seria dni nauki z rzędu: {streak}."
BTN_PRACTICE = "🎯 Ćwicz: {name}"
PROGRESS_READY = "Ostatnie egzaminy próbne są zdane. To dobry znak przed egzaminem w WORD! 💪"
PROGRESS_NOT_READY = (
    "Przed egzaminem w WORD celuj w wynik co najmniej {threshold} pkt w kilku egzaminach próbnych z rzędu."
)

# --- Reset (FR-15) ---
RESET_CONFIRM = "Czy na pewno usunąć wszystkie Twoje postępy i historię? Tej operacji nie można cofnąć."
RESET_DONE = "Twoje postępy zostały usunięte."
RESET_KEPT = "W porządku, niczego nie usunąłem."
YES_NO_RETRY = "Odpowiedz „tak” albo „nie”."

# --- Zapytaj eksperta (FR-10, FR-13) ---
EXPERT_PROMPT = (
    "Zadaj pytanie o przepisy ruchu drogowego lub egzamin na prawo jazdy, "
    "np. „kto ma pierwszeństwo na rondzie?”. Napisz „menu”, aby wrócić."
)
EXPERT_OFF_TOPIC = (
    "Mogę rozmawiać tylko o przepisach ruchu drogowego i nauce do egzaminu na prawo jazdy. "
    "Zadaj pytanie z tego zakresu albo wróć do nauki."
)
EXPERT_NO_AI = "Asystent AI jest teraz niedostępny, ale znalazłem w bazie pytań informacje, które mogą pomóc:"
EXPERT_NO_AI_NOTHING = (
    "Asystent AI jest teraz niedostępny i nie znalazłem w bazie nic na ten temat. "
    "Spróbuj inaczej sformułować pytanie albo wróć do nauki."
)
EXPERT_TOO_LONG = "Pytanie jest za długie. Skróć je do {limit} znaków."
EXPERT_RATE_LIMITED = (
    "Wykorzystano limit pytań do eksperta ({limit} na godzinę). Spróbuj ponownie za {minutes} min, "
    "a w międzyczasie poćwicz w nauce tematycznej."
)
EXPERT_DISCLAIMER = "Odpowiedź AI ma charakter edukacyjny. W razie wątpliwości sprawdź aktualny tekst ustawy."
BTN_ASK_AGAIN = "Zadaj kolejne pytanie"

# --- Błędy ---
ERROR_GENERIC = "Ups, coś poszło nie tak po mojej stronie. Spróbuj ponownie albo napisz „menu”."
