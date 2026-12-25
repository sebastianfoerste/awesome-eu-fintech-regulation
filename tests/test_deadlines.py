"""Offline checks on the calendar of dates of application, docs/deadlines.md, and on scripts/deadlines.py.

The page may list only dates the repository already records. So the checks read the committed
page back and compare every row with data/level2.csv: no date that is not there, none left
out, the link and the place it names correct, and the split made at the tracker's check date.
"""

import re

import pytest

import cellar
import deadlines
import export_json
import level2

ROWS, _ = level2.read_csv()
BY_CELEX = {row["celex"]: row for row in ROWS}
PAGE = deadlines.DEADLINES_PATH.read_text(encoding="utf-8")
CHECKED = level2.checked_date(level2.DOCS_PATH.read_text(encoding="utf-8"))
ROW = re.compile(r"^\| (?P<date>\d{4}-\d{2}-\d{2})(?P<part> \(in part\))? \| \[(?P<act>[^\]]+)\]\((?P<url>[^)]+)\) \| "
                 r"\[(?P<regime>[^\]]+)\]\(level2\.md#(?P<anchor>[^)]+)\) \| (?P<subject>.+) \| "
                 r"`data/level2\.csv`, row `(?P<celex>\w+)`, column `(?P<column>\w+)` \|$")
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
LONG_DATE = re.compile(r"\b\d{1,2} [A-Z][a-z]+ \d{4}\b")


def tables(page):
    """{heading: the parsed rows under it} for a rendered page; every table line has to parse."""
    found, heading = {}, None
    for line in page.splitlines():
        if line.startswith("## "):
            heading = line[3:]
            found[heading] = []
        elif heading and line.startswith("|") and not line.startswith(("| Applies from |", "|---")):
            match = ROW.match(line)
            assert match, f"not a calendar row: {line}"
            found[heading].append(match.groupdict())
    return found


def test_committed_page_is_current():
    assert deadlines.main(["--check"]) == 0, "run: python scripts/deadlines.py"


def test_every_date_on_the_page_is_recorded_in_the_csv_for_that_act():
    listed = [row for rows in tables(PAGE).values() for row in rows]
    assert listed
    for item in listed:
        row = BY_CELEX[item["celex"]]
        assert item["column"] in ("applies_from", "applies_in_part_from")
        assert item["date"] in row[item["column"]].split("; "), item
        assert bool(item["part"]) == (item["column"] == "applies_in_part_from"), item
        assert (item["act"], item["url"], item["regime"]) == (row["act"], level2.eurlex(row), row["regime"]), item
        assert item["url"].startswith("https://eur-lex.europa.eu/eli/"), "each row links the Official Journal text"
        assert item["subject"] == level2.cell(level2.subject(row["title"]))
        assert row["in_force"] == "true", f"{item['celex']} is no longer in force"


def test_page_leaves_out_no_date_of_application_of_an_act_in_force():
    on_page = sorted((item["celex"], item["column"], item["date"]) for rows in tables(PAGE).values() for item in rows)
    in_csv = sorted((row["celex"], column, date) for row in ROWS if row["in_force"] == "true"
                    for column in ("applies_from", "applies_in_part_from") for date in row[column].split("; ") if date)
    assert on_page == in_csv
    assert len(on_page) == len(set(on_page))


def test_page_is_split_at_the_trackers_check_date_and_sorted():
    day = cellar.long_date(CHECKED)
    (first, later), (second, earlier) = tables(PAGE).items()
    assert (first, second) == (f"After {day} ({len(later)})", f"On or before {day} ({len(earlier)})")
    assert all(item["date"] > CHECKED for item in later) and all(item["date"] <= CHECKED for item in earlier)
    assert [item["date"] for item in later] == sorted(item["date"] for item in later)
    assert [item["date"] for item in earlier] == sorted((item["date"] for item in earlier), reverse=True)
    assert f"Tracker checked against CELLAR on {day}." in PAGE


def test_page_states_no_date_that_the_tracker_does_not_hold():
    in_csv = {date for row in ROWS for column in ("applies_from", "applies_in_part_from")
              for date in row[column].split("; ") if date}
    assert set(ISO_DATE.findall(PAGE)) <= in_csv
    assert set(LONG_DATE.findall(PAGE)) == {cellar.long_date(CHECKED)}


def test_page_links_the_tracker_and_carries_its_notice():
    tracker = level2.DOCS_PATH.read_text(encoding="utf-8")
    assert export_json.NOTICE in PAGE and "do not edit this page by hand" in PAGE
    for item in (item for rows in tables(PAGE).values() for item in rows):
        assert item["anchor"] == level2.anchor(item["regime"]) and f"\n## {item['regime']}\n" in tracker
    widths = {len(re.findall(r"(?<!\\)\|", line)) for line in PAGE.splitlines() if line.startswith("|")}
    assert widths == {len(deadlines.HEADERS) + 1}


# The script on a small tracker (the `repo` fixture in conftest.py), checked on 8 November 2026.


def test_calendar_of_a_small_tracker(repo):
    page = deadlines.render(repo.rows, repo.checked)
    later, earlier = tables(page).values()
    assert "## After 8 November 2026 (2)" in page and "## On or before 8 November 2026 (3)" in page
    # The same date keeps the order of the CSV; a date on the check date itself is not "after" it.
    assert [(item["date"], item["celex"]) for item in later] == [("2027-01-01", "32025R1264"), ("2027-01-01", "32024R1774")]
    assert [(item["date"], item["part"], item["celex"]) for item in earlier] == [
        ("2026-11-08", " (in part)", "32025R0002"), ("2026-01-01", None, "32025R0002"),
        ("2025-11-01", " (in part)", "32025R0002")]
    assert "32025R0003" not in page, "an act without a date of application is not listed"
    assert "32025R0004" not in page and "2027-06-01" not in page, "an act no longer in force is not listed"
    assert later[1]["regime"] == "DORA" and later[1]["anchor"] == "dora"


def test_calendar_is_split_at_the_date_given_not_at_todays_date(repo):
    assert "## After 1 January 2020 (5)" in deadlines.render(repo.rows, "2020-01-01")
    page = deadlines.render(repo.rows, "2030-01-01")
    assert "## After 1 January 2030 (0)\n\nNone recorded.\n" in page and "## On or before 1 January 2030 (5)" in page
    assert "None recorded." in deadlines.render([repo.act("32025R0003")], "2026-11-08").split("## On or before")[1]


def test_check_writes_nothing_and_fails_until_the_page_is_written(repo, capsys):
    assert deadlines.main(["--check"]) == 1 and not repo.deadlines.exists()
    assert "Run: python scripts/deadlines.py" in capsys.readouterr().err
    assert deadlines.main([]) == 0 and deadlines.main(["--check"]) == 0
    written = repo.deadlines.read_bytes()

    repo.write(rows=[*repo.rows, repo.act("32025R0007", applies_from="2027-03-01")])
    assert deadlines.main(["--check"]) == 1 and repo.deadlines.read_bytes() == written
    repo.write(rows=repo.rows[:-1], checked="2026-11-15")
    assert deadlines.main(["--check"]) == 1 and repo.deadlines.read_bytes() == written
    assert deadlines.main([]) == 0 and deadlines.main(["--check"]) == 0
    assert "## After 15 November 2026 (2)" in repo.deadlines.read_text(encoding="utf-8")


def test_calendar_takes_no_date_from_the_clock(repo):
    repo.docs.write_text("# Level 2 tracker\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="checked against CELLAR"):
        deadlines.main([])
    assert not repo.deadlines.exists()
