"""Offline checks on scripts/digest.py, the draft of a change digest.

The draft is for a person to review, so the checks are that it says so, that it restates the
committed change log and nothing else, that it takes no date from the clock, and that running
the script changes no file and publishes nothing.
"""

import re

import pytest

import cellar
import digest
import export_json
import level2

DOCS = level2.DOCS_PATH.read_text(encoding="utf-8")
LOG = level2.read_log()
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
LONG_DATE = re.compile(r"\b\d{1,2} [A-Z][a-z]+ \d{4}\b")


def draft(capsys, *arguments):
    assert digest.main(list(arguments)) == 0
    return capsys.readouterr().out


def checks(text):
    return re.findall(r"^## Check of (.+)$", text, re.M)


def bullets(text):
    return [line for line in text.splitlines() if line.startswith("- ") and "(`3" in line]


def test_draft_says_that_it_is_a_draft_before_anything_else(capsys):
    text = draft(capsys)
    title, blank, notice = text.splitlines()[:3]
    assert title == digest.TITLE and "draft for human review" in title and blank == ""
    assert notice.startswith("> **DRAFT: not reviewed, not for publication.**")
    assert "does not by itself mean that the act was amended" in notice and export_json.NOTICE in notice
    assert "- [ ] Every entry read against the linked Official Journal text." in text


def test_draft_restates_the_committed_log_in_the_words_of_the_tracker_page(capsys):
    text = draft(capsys)
    assert LOG and len(bullets(text)) == len(LOG)
    assert checks(text) == [cellar.long_date(date) for date in sorted({entry["checked"] for entry in LOG}, reverse=True)]
    shown = {entry["checked"] for date, entries in level2.recent(LOG) for entry in entries}
    for entry, bullet in zip(sorted(LOG, key=lambda entry: entry["checked"], reverse=True), bullets(text)):
        assert f"(`{entry['celex']}`): {entry['detail']}" in bullet
        if entry["checked"] in shown:  # the page lists only its newest checks
            assert bullet in DOCS.splitlines(), bullet
    assert f"- Logged in the period: {len(LOG)} " in text
    assert f"- Tracker last checked against CELLAR on {cellar.long_date(level2.checked_date(DOCS))}." in text


def test_draft_states_no_date_that_the_log_and_the_tracker_do_not_hold(capsys):
    text = draft(capsys)
    log = level2.LOG_PATH.read_text(encoding="utf-8")
    assert set(ISO_DATE.findall(text)) <= set(ISO_DATE.findall(log))
    known = {cellar.long_date(entry["checked"]) for entry in LOG} | {cellar.long_date(level2.checked_date(DOCS))}
    assert set(LONG_DATE.findall(text)) <= known | set(LONG_DATE.findall(level2.CSV_PATH.read_text(encoding="utf-8")))


def test_running_the_script_changes_no_file_and_gives_the_same_draft(capsys, tmp_path, monkeypatch):
    tracked = [level2.README_PATH, level2.CSV_PATH, level2.LOG_PATH, level2.DOCS_PATH, export_json.EXPORT_PATH]
    before = [path.read_bytes() for path in tracked]
    monkeypatch.chdir(tmp_path)
    assert draft(capsys) == draft(capsys)
    assert [path.read_bytes() for path in tracked] == before
    assert list(tmp_path.iterdir()) == [], "without --output the draft is printed, not written"


def test_no_workflow_runs_or_publishes_the_digest():
    for workflow in (level2.ROOT / ".github" / "workflows").glob("*.yml"):
        assert "digest.py" not in workflow.read_text(encoding="utf-8"), workflow.name


# The script on a small tracker (the `repo` fixture in conftest.py). Its log has one change of
# 25 October, two of 1 November and one of 8 November 2026, the last for an act no longer tracked.


def test_draft_of_a_small_log(repo, capsys):
    text = draft(capsys)
    assert checks(text) == ["8 November 2026", "1 November 2026", "25 October 2026"]
    assert "- Period: every check in the change log." in text
    assert "- Logged in the period: 4 changes, under 3 check dates." in text
    assert "- Tracker last checked against CELLAR on 8 November 2026." in text
    first = text[text.index("## Check of 1 November 2026"):text.index("## Check of 25 October 2026")]
    assert first.index("New acts (1):") < first.index("In-force flag changed (1):"), "kinds in the tracker page's order"
    assert ("- MiCAR: [Delegated Regulation (EU) 2025/1264](https://eur-lex.europa.eu/eli/reg_del/2025/1264/oj) "
            "(`32025R1264`): adopted 2025-06-27, in force from 2025-10-23, in force: true\n"
            "  - Subject (from the official title): Regulatory technical standards on sample subject 1264\n") in first
    removed = text[text.index("## Check of 8 November 2026"):text.index("## Check of 1 November 2026")]
    assert "No longer returned by CELLAR (1):" in removed
    assert "(https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32025R0009)" in removed
    assert "Subject" not in removed, "the tracker no longer has the title of a removed act"


def test_summary_counts_each_kind_per_level_1_act(repo, capsys):
    text = draft(capsys)
    table = [line for line in text[text.index("## Summary"):text.index("## Check of")].splitlines() if line.startswith("|")]
    assert table == ["| Level 1 act | New acts | In-force flag changed | Other changes | No longer returned by CELLAR |",
                     "|---|--:|--:|--:|--:|",
                     "| MiCAR | 1 | 0 | 1 | 1 |",
                     "| DORA | 0 | 1 | 0 | 0 |"]


@pytest.mark.parametrize("arguments, period, dates", [
    (["--month", "2026-11"], "checks dated in November 2026", ["8 November 2026", "1 November 2026"]),
    (["--month", "2026-10"], "checks dated in October 2026", ["25 October 2026"]),
    (["--since", "2026-11-01"], "checks dated from 1 November 2026", ["8 November 2026", "1 November 2026"]),
    (["--until", "2026-11-01"], "checks dated up to 1 November 2026", ["1 November 2026", "25 October 2026"]),
    (["--since", "2026-10-26", "--until", "2026-11-07"], "checks dated from 26 October 2026 to 7 November 2026",
     ["1 November 2026"]),
    (["--since", "2026-11-08", "--until", "2026-11-08"], "checks dated from 8 November 2026 to 8 November 2026",
     ["8 November 2026"]),
])
def test_period_options_select_whole_checks_and_both_ends_count(repo, capsys, arguments, period, dates):
    text = draft(capsys, *arguments)
    assert f"- Period: {period}." in text
    assert checks(text) == dates


def test_a_period_without_changes_gives_a_draft_that_says_so(repo, capsys):
    text = draft(capsys, "--month", "2026-12")
    assert text.startswith(digest.TITLE) and "DRAFT: not reviewed" in text
    assert "- Logged in the period: 0 changes, under 0 check dates." in text
    assert "The change log records no change in this period." in text
    assert "## Summary" not in text and "## Check of" not in text
    repo.write(entries=[])
    assert "The change log records no change in this period." in draft(capsys)


@pytest.mark.parametrize("arguments", [
    ["--month", "2026-13"], ["--month", "2026-1"], ["--month", "December 2026"],
    ["--since", "2026-11-31"], ["--until", "20261108"], ["--since", "1 November 2026"],
    ["--month", "2026-11", "--since", "2026-11-01"], ["--month", "2026-11", "--until", "2026-11-30"],
    ["--since", "2026-11-08", "--until", "2026-11-01"],
])
def test_digest_refuses_a_period_it_cannot_read(repo, capsys, arguments):
    with pytest.raises(SystemExit) as refusal:
        digest.main(arguments)
    assert refusal.value.code == 2
    assert capsys.readouterr().out == ""


def test_output_option_writes_the_draft_to_a_file_instead_of_printing_it(repo, capsys):
    target = repo.folder / "draft.md"
    assert digest.main(["--month", "2026-11", "--output", str(target)]) == 0
    assert capsys.readouterr().out == ""
    assert target.read_text(encoding="utf-8") == draft(capsys, "--month", "2026-11")


def test_digest_takes_no_date_from_the_clock_and_refuses_a_malformed_log(repo, capsys):
    repo.docs.write_text("# Level 2 tracker\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="checked against CELLAR"):
        digest.main([])
    repo.write()
    repo.log.write_text("<<<<<<< HEAD\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="header"):
        digest.main([])
    assert capsys.readouterr().out == ""
