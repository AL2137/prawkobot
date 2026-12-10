"""Import pytań z pliku JSON lub CSV do bazy (FR-14, US-06).

Przykłady (uruchamiane z katalogu bot/):
    python -m tools.import_questions data/questions.json --dry-run
    python -m tools.import_questions nowe_pytania.csv
    python -m tools.import_questions data/questions.json --output data/questions.json

Bez --output pytania trafiają do Cosmos DB wskazanej w COSMOS_ENDPOINT (plik .env lub
zmienne środowiskowe); baza i kontenery są tworzone, jeśli nie istnieją (wymaga COSMOS_KEY).

Format CSV (separator , lub ;, kodowanie UTF-8), nagłówki:
    id,category,type,points,text,answer_a,answer_b,answer_c,correct,legalBasis,staticExplanation,media_url,media_alt
Dla pytań podstawowych (type=basic) kolumny answer_* zostają puste, a correct to TAK lub NIE.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
from pathlib import Path
from typing import List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import DefaultConfig  # noqa: E402
from services.question_service import validate_question  # noqa: E402


def _row_to_question(row: dict) -> dict:
    row = {(k or "").strip(): (v or "").strip() for k, v in row.items()}
    question_type = row.get("type", "").lower()
    if question_type == "basic":
        answers = {"TAK": "Tak", "NIE": "Nie"}
    else:
        answers = {"A": row.get("answer_a", ""), "B": row.get("answer_b", ""), "C": row.get("answer_c", "")}
    media = None
    if row.get("media_url"):
        media = {"url": row["media_url"], "altText": row.get("media_alt") or row.get("text", "")}
    return {
        "id": row.get("id", ""),
        "category": row.get("category", ""),
        "type": question_type,
        "points": int(row["points"]) if row.get("points", "").isdigit() else 0,
        "text": row.get("text", ""),
        "answers": answers,
        "correct": row.get("correct", "").upper(),
        "media": media,
        "legalBasis": row.get("legalBasis") or None,
        "staticExplanation": row.get("staticExplanation") or None,
        "source": row.get("source") or "import-csv",
    }


def load_file(path: Path) -> List[dict]:
    if path.suffix.lower() == ".json":
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
        return data["questions"] if isinstance(data, dict) else data
    if path.suffix.lower() == ".csv":
        with open(path, encoding="utf-8-sig", newline="") as file:
            sample = file.read(4096)
            file.seek(0)
            dialect = csv.Sniffer().sniff(sample, delimiters=",;")
            return [_row_to_question(row) for row in csv.DictReader(file, dialect=dialect)]
    raise ValueError("Obsługiwane formaty: .json i .csv")


def validate_all(questions: List[dict]) -> Tuple[List[dict], List[str]]:
    valid, problems, seen = [], [], set()
    for number, question in enumerate(questions, start=1):
        label = question.get("id") or f"pozycja {number}"
        errors = validate_question(question)
        if question.get("id") in seen:
            errors.append("zduplikowane id")
        if errors:
            problems.append(f"{label}: {'; '.join(errors)}")
            continue
        seen.add(question["id"])
        question["points"] = int(question["points"])
        valid.append(question)
    return valid, problems


async def upload(questions: List[dict], config: DefaultConfig) -> int:
    from repositories.cosmos_repo import CosmosContext, CosmosQuestionRepository

    context = CosmosContext(
        config.COSMOS_ENDPOINT, config.COSMOS_KEY, config.COSMOS_DATABASE, create_if_missing=bool(config.COSMOS_KEY)
    )
    try:
        return await CosmosQuestionRepository(context).upsert_questions(questions)
    finally:
        await context.close()


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import pytań PrawkoBot do Cosmos DB lub pliku JSON")
    parser.add_argument("file", type=Path, help="plik .json lub .csv z pytaniami")
    parser.add_argument("--dry-run", action="store_true", help="tylko walidacja, bez zapisu")
    parser.add_argument("--output", type=Path, help="zapisz poprawne pytania do pliku JSON zamiast do Cosmos DB")
    parser.add_argument("--strict", action="store_true", help="przerwij, jeśli którekolwiek pytanie jest błędne")
    args = parser.parse_args(argv)

    questions = load_file(args.file)
    valid, problems = validate_all(questions)
    print(f"Wczytano {len(questions)} pytań, poprawnych: {len(valid)}, błędnych: {len(problems)}.")
    for problem in problems:
        print(f"  ✗ {problem}")
    by_type = {}
    for question in valid:
        key = (question["type"], question["points"])
        by_type[key] = by_type.get(key, 0) + 1
    for (question_type, points), count in sorted(by_type.items()):
        print(f"  {question_type:<10} {points} pkt: {count}")

    if problems and args.strict:
        print("Przerwano (--strict).")
        return 1
    if args.dry_run:
        return 0
    if args.output:
        with open(args.output, "w", encoding="utf-8") as file:
            json.dump(valid, file, ensure_ascii=False, indent=2)
            file.write("\n")
        print(f"Zapisano {len(valid)} pytań do {args.output}.")
        return 0
    config = DefaultConfig()
    if not config.COSMOS_ENDPOINT:
        print("Brak COSMOS_ENDPOINT. Ustaw go w .env albo użyj --output.")
        return 2
    saved = asyncio.run(upload(valid, config))
    print(f"Zapisano {saved} pytań w Cosmos DB ({config.COSMOS_DATABASE}/questions).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
