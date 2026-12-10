"""Import pytań z JSON i CSV (FR-14, US-06)."""

import json

from conftest import QUESTIONS_FILE, make_question

from tools import import_questions as tool

CSV_HEADER = (
    "id;category;type;points;text;answer_a;answer_b;answer_c;correct;legalBasis;staticExplanation;media_url;media_alt\n"
)


def test_load_sample_json():
    questions = tool.load_file(QUESTIONS_FILE)
    valid, problems = tool.validate_all(questions)
    assert len(valid) == len(questions) == 62 and problems == []


def test_load_csv_basic_and_specialist(tmp_path):
    path = tmp_path / "pytania.csv"
    path.write_text(
        CSV_HEADER
        + "C-1;znaki;basic;3;Czy to znak stop?;;;;tak;Art. 1;Tak, to znak.;https://x/stop.png;Znak B-20\n"
        + "C-2;predkosc;specialist;2;Ile km/h?;50;70;90;a;;;;\n",
        encoding="utf-8-sig",
    )
    questions = tool.load_file(path)
    valid, problems = tool.validate_all(questions)
    assert problems == []
    basic, specialist = valid
    assert basic["answers"] == {"TAK": "Tak", "NIE": "Nie"} and basic["correct"] == "TAK"
    assert basic["media"] == {"url": "https://x/stop.png", "altText": "Znak B-20"}
    assert specialist["answers"] == {"A": "50", "B": "70", "C": "90"} and specialist["correct"] == "A"
    assert specialist["points"] == 2 and specialist["media"] is None


def test_validation_reports_bad_and_duplicate_rows():
    questions = [make_question("D-1"), make_question("D-1"), make_question("D-2", correct="X")]
    valid, problems = tool.validate_all(questions)
    assert [q["id"] for q in valid] == ["D-1"]
    assert any("zduplikowane id" in p for p in problems)
    assert any(p.startswith("D-2:") for p in problems)


def test_cli_output_to_json_file(tmp_path, capsys):
    source = tmp_path / "in.json"
    source.write_text(json.dumps({"questions": [make_question("J-1"), make_question("J-2", points=9)]}), "utf-8")
    target = tmp_path / "out.json"
    assert tool.main([str(source), "--output", str(target)]) == 0
    assert [q["id"] for q in json.loads(target.read_text("utf-8"))] == ["J-1"]
    assert "poprawnych: 1, błędnych: 1" in capsys.readouterr().out


def test_cli_strict_and_dry_run(tmp_path):
    source = tmp_path / "in.json"
    source.write_text(json.dumps([make_question("S-1", correct="X")]), "utf-8")
    assert tool.main([str(source), "--strict"]) == 1
    assert tool.main([str(source), "--dry-run"]) == 0


def test_cli_requires_cosmos_endpoint(tmp_path):
    source = tmp_path / "in.json"
    source.write_text(json.dumps([make_question("S-1")]), "utf-8")
    assert tool.main([str(source)]) == 2
