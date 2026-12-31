from app.services.asking import questions_from


def ask(title: str, heading: str) -> str:
    return f"What does \u201c{title}\u201d say about \u201c{heading}\u201d?"


def test_documents_take_turns() -> None:
    found = [("Leave", f"Rule {word}") for word in ("one", "two", "three", "four", "five")]
    assert questions_from([*found, ("Travel", "Hotels")]) == [
        ask("Leave", "Rule one"),
        ask("Travel", "Hotels"),
        ask("Leave", "Rule two"),
        ask("Leave", "Rule three"),
    ]


def test_numbers_repeats_and_spaces_are_cleaned() -> None:
    found = [("Leave", "3.2  Sick\n leave"), ("Leave", "Sick leave"), ("Leave", "a) Parents")]
    assert questions_from(found) == [ask("Leave", "Sick leave"), ask("Leave", "Parents")]


def test_headings_that_say_nothing_are_left_out() -> None:
    empty = [
        "Leave",
        "Sheet1",
        "Table of contents",
        "Introduction",
        "Part IV",
        "2024",
        "x",
        "A" * 90,
    ]
    assert questions_from(("Leave", heading) for heading in empty) == []
