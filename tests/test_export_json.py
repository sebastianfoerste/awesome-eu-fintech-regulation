"""Offline checks on the JSON export, data/export.json, and on scripts/export_json.py.

The export is a copy, so the checks are about the copy being faithful: the committed file
matches its sources, every README entry is in it once and word for word, the tracker part says
what data/level2.csv and docs/level2.md say, no date appears that the sources do not hold, and
`--check` notices every kind of staleness without writing anything.
"""

import json
import re

import pytest

import cellar
import export_json
import level2
import verify_celex

README = level2.README_PATH.read_text(encoding="utf-8")
DOCS = level2.DOCS_PATH.read_text(encoding="utf-8")
ROWS, _ = level2.read_csv()
TEXT = export_json.EXPORT_PATH.read_text(encoding="utf-8")
EXPORT = json.loads(TEXT)
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
LONG_DATE = re.compile(r"\b\d{1,2} [A-Z][a-z]+ \d{4}\b")


def parts(export):
    """Every section and subsection of the exported list, in order."""
    for section in export["list"]["sections"]:
        yield section
        yield from section["subsections"]


def entries(export):
    return [entry for part in parts(export) for entry in part["entries"]]


def test_committed_export_is_current():
    assert export_json.main(["--check"]) == 0, "run: python scripts/export_json.py"


def test_export_is_the_same_on_every_run():
    assert export_json.render() == export_json.render() == TEXT
    assert TEXT.endswith("}\n") and "\r" not in TEXT
    assert list(EXPORT) == ["schema_version", "repository", "license", "generated_by", "generated_from", "notice",
                            "list", "level2"]


def test_every_readme_entry_is_exported_once_word_for_word_and_in_order():
    lines = README.splitlines()
    in_readme = [line for line in lines[lines.index("## Contents"):]
                 if line.startswith("- ") and not re.match(r"^- \[[^\]]+\]\(#", line)]
    exported = [f"- [{entry['name']}]({entry['url']}) - {entry['description']}" for entry in entries(EXPORT)]
    assert in_readme and exported == in_readme


def test_exported_sections_are_the_contents_of_the_readme():
    contents = re.findall(r"^- \[([^\]]+)\]\(#([^)]+)\)$", README, re.M)
    assert [(section["title"], section["anchor"]) for section in EXPORT["list"]["sections"]] == contents
    assert EXPORT["list"]["title"] == "Awesome EU Fintech Regulation"
    assert f"> {EXPORT['list']['description']}" in README.splitlines()


def test_notes_are_readme_paragraphs_and_the_disclosure_is_kept():
    lines = README.splitlines()
    for part in parts(EXPORT):
        for paragraph in (part["note"] or "").split("\n\n"):
            assert not paragraph or paragraph in lines, paragraph
    [curator] = [part for part in parts(EXPORT) if part["title"] == "Maintained by the curator"]
    assert curator["note"].startswith("Disclosure:") and curator["note"] in lines
    assert curator["entries"] and all("github.com/sebastianfoerste/" in entry["url"] for entry in curator["entries"])


def test_links_inside_descriptions_are_listed_with_their_address():
    for entry in entries(EXPORT):
        for link in entry["links"]:
            assert f"[{link['text']}]({link['url']})" in entry["description"]
    amendment = [link for entry in entries(EXPORT) for link in entry["links"] if link["celex"] == "32026R1744"]
    assert amendment and amendment[0]["text"] == "Regulation (EU) 2026/1744"


def test_eur_lex_entries_carry_the_celex_number_and_dates_verify_celex_reads():
    by_url = {entry["url"]: entry for entry in entries(EXPORT)}
    checked = verify_celex.entries(level2.README_PATH)
    assert checked
    for found in checked:
        entry = by_url[found.url]
        assert entry["celex"] == found.celex
        status = entry["status"] or {}
        assert (status.get("adopted"), status.get("entry_into_force")) == (found.adopted, found.in_force)
    assert all(entry["celex"] is None for entry in entries(EXPORT) if "eur-lex.europa.eu" not in entry["url"])


def test_status_lines_are_read_in_the_fixed_wording_only():
    assert export_json.status("RTS. Adopted 27 June 2025, in force 23 October 2025.") == {
        "state": "adopted", "adopted": "2025-06-27", "entry_into_force": "2025-10-23", "applies_from": None}
    assert export_json.status("RTS. Adopted 27 June 2025, in force 23 October 2025, applies from 1 January 2026.") == {
        "state": "adopted", "adopted": "2025-06-27", "entry_into_force": "2025-10-23", "applies_from": "2026-01-01"}
    assert export_json.status("Draft. Submitted 13 June 2024; amended on 28 August 2025; not yet adopted.") == {
        "state": "not yet adopted", "submitted": "2024-06-13"}
    assert export_json.status("Adopted 27 June 2025, in force 23 October 2025, and more text.") is None
    assert export_json.status("Status tracker for every technical standard.") is None


def test_the_pending_count_of_the_status_line_matches_the_export():
    pending = sum((entry["status"] or {}).get("state") == "not yet adopted" for entry in entries(EXPORT))
    assert pending == level2.pending_count(README)


def test_celex_numbers_are_read_from_eur_lex_addresses_only():
    assert export_json.celex_of("https://eur-lex.europa.eu/eli/reg_del/2025/1264/oj") == "32025R1264"
    assert export_json.celex_of("https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32014L0065") == "32014L0065"
    assert export_json.celex_of("https://eur-lex.europa.eu/homepage.html") is None
    assert export_json.celex_of("https://example.org/eli/reg_del/2025/1264/oj?uri=CELEX:32025R1264") is None


def test_tracker_part_says_what_the_csv_says():
    tracker = EXPORT["level2"]
    assert [(act["regime"], act["celex"]) for act in tracker["acts"]] == [(row["regime"], row["celex"]) for row in ROWS]
    for act, row in zip(tracker["acts"], ROWS):
        for column in ("act", "title", "adopted", "entry_into_force", "end_of_validity", "eli"):
            assert (act[column] or "") == row[column], (row["celex"], column)
        assert "; ".join(act["applies_from"]) == row["applies_from"], row["celex"]
        assert "; ".join(act["applies_in_part_from"]) == row["applies_in_part_from"], row["celex"]
        assert act["in_force"] is (row["in_force"] == "true"), row["celex"]
        assert act["url"] == level2.eurlex(row) and act["url"].startswith("https://eur-lex.europa.eu/eli/")
        assert act["subject"] == level2.subject(row["title"]) and act["annotations"] == {}


def test_tracker_part_carries_the_check_date_and_the_counts_of_the_tracker_page():
    tracker = EXPORT["level2"]
    assert tracker["checked"] == level2.checked_date(DOCS)
    assert f"Checked against CELLAR on {cellar.long_date(tracker['checked'])}." in DOCS
    assert tracker["source"] == {"name": "CELLAR", "sparql_endpoint": cellar.ENDPOINT}
    assert [regime["name"] for regime in tracker["regimes"]] == [regime.name for regime in level2.REGIMES]
    for regime in tracker["regimes"]:
        line = (f"| [{regime['name']}](#{regime['anchor']}), {regime['citation']} | {regime['in_force']} | "
                f"{regime['no_longer_in_force']} |")
        assert line in DOCS, line
        assert f"Level 1 act: [{regime['citation']}]({regime['url']})." in DOCS
        assert not regime["note"] or regime["note"] in DOCS


def test_change_log_is_exported_whole_with_a_link_per_row():
    changes = EXPORT["level2"]["changes"]
    assert [{key: change[key] for key in level2.LOG_COLUMNS} for change in changes] == level2.read_log()
    for change in changes:
        assert f"[{change['act']}]({change['url']})" in DOCS


def test_no_date_is_in_the_export_that_its_sources_do_not_hold():
    sources = README + DOCS + level2.CSV_PATH.read_text(encoding="utf-8") + level2.LOG_PATH.read_text(encoding="utf-8")
    written_out = set(LONG_DATE.findall(sources))  # "27 June 2025" in the README and in the official titles
    known = set(ISO_DATE.findall(sources))
    for text in LONG_DATE.findall(README):  # the status lines, which the export also gives as 2025-06-27
        known.add(cellar.iso_date(text))
    assert ISO_DATE.findall(TEXT) and set(ISO_DATE.findall(TEXT)) <= known
    assert set(LONG_DATE.findall(TEXT)) <= written_out


def test_notice_repository_and_licence_are_copied_from_the_repository():
    citation = export_json.CITATION_PATH.read_text(encoding="utf-8")
    assert EXPORT["notice"] == export_json.NOTICE and export_json.NOTICE in DOCS
    assert f'repository-code: "{EXPORT["repository"]}"' in citation
    assert f"license: {EXPORT['license']}\n" in citation
    assert all((level2.ROOT / source).is_file() for source in EXPORT["generated_from"])


# The script on a small list and tracker (the `repo` fixture in conftest.py).


def test_list_is_read_section_by_section(repo):
    export = export_json.build()
    listed = export["list"]
    assert (listed["title"], listed["description"]) == ("Sample list", "A sample list for the tests.")
    assert [section["title"] for section in listed["sections"]] == ["Level 2 measures", "Tools"]  # not Contributing
    measures, tools = listed["sections"]
    assert measures["note"] == "A note on the section." and measures["subsections"] == []
    act, draft = measures["entries"]
    assert act["celex"] == "32025R1264" and act["status"]["applies_from"] == "2026-01-01"
    assert draft["celex"] is None and draft["status"] == {"state": "not yet adopted", "submitted": "2024-06-13"}
    assert draft["links"] == [{"text": "Regulation (EU) 2023/1114", "celex": "32023R1114",
                               "url": "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32023R1114"}]
    assert [entry["name"] for entry in tools["entries"]] == ["Sample tool A"] and tools["note"] is None
    [curator] = tools["subsections"]
    assert curator["anchor"] == "maintained-by-the-curator"
    assert curator["note"] == "Disclosure: this one is maintained by the author of this list."
    assert [entry["name"] for entry in curator["entries"]] == ["Sample tool B"]
    assert "introduction bullet" not in json.dumps(export)
    assert (export["repository"], export["license"]) == ("https://example.org/sample-list", "CC0-1.0")


def test_tracker_is_read_with_flags_notes_and_the_whole_log(repo):
    rows = [*repo.rows, {**repo.act("32025R0005"), "in_force": ""}]
    rows[0] = {**rows[0], "article": "Art. 45(7)(b)", "what_it_fixes": "  Sample \n note. ", "scratch": "not exported"}
    repo.write(rows=rows, extra=["article", "what_it_fixes", "scratch"])
    tracker = export_json.build()["level2"]
    by_celex = {act["celex"]: act for act in tracker["acts"]}
    assert tracker["checked"] == "2026-11-08"
    assert by_celex["32025R1264"]["annotations"] == {"article": "Art. 45(7)(b)", "what_it_fixes": "Sample note."}
    assert by_celex["32025R0003"]["annotations"] == {} and by_celex["32025R0003"]["applies_from"] == []
    assert by_celex["32025R0002"]["applies_in_part_from"] == ["2025-11-01", "2026-11-08"]
    assert by_celex["32025R0004"]["in_force"] is False and by_celex["32025R0004"]["end_of_validity"] == "2026-06-30"
    assert by_celex["32025R0005"]["in_force"] is None and by_celex["32025R0003"]["end_of_validity"] is None
    assert by_celex["32025R0003"]["subject"] == "Regulatory technical standards on sample subject 3"
    micar, dora = tracker["regimes"][:2]
    assert (micar["in_force"], micar["no_longer_in_force"], dora["in_force"]) == (3, 2, 1)
    assert [change["celex"] for change in tracker["changes"]] == [entry["celex"] for entry in repo.entries]
    removed = tracker["changes"][-1]  # not in the CSV any more, so only its CELEX number is known
    assert removed["url"] == "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32025R0009"
    assert tracker["changes"][1]["url"] == "https://eur-lex.europa.eu/eli/reg_del/2024/1774/oj"


def test_check_writes_nothing_and_fails_until_the_export_is_written(repo, capsys):
    assert export_json.main(["--check"]) == 1 and not repo.export.exists()
    assert "export.json" in capsys.readouterr().err
    assert export_json.main([]) == 0 and export_json.main(["--check"]) == 0
    written = repo.export.read_bytes()
    assert json.loads(written) == export_json.build() and written.endswith(b"}\n")
    assert export_json.main([]) == 0 and repo.export.read_bytes() == written


def stale_readme(repo):
    repo.readme.write_text(repo.readme.read_text(encoding="utf-8").replace("- A tool.", "- A tool, reworded."),
                           encoding="utf-8")


def stale_csv(repo):
    repo.write(rows=[*repo.rows, repo.act("32025R0007")])


def stale_log(repo):
    repo.write(entries=[*repo.entries, repo.change("2026-11-08", "32025R0003")])


def stale_check_date(repo):
    repo.write(checked="2026-11-15")


@pytest.mark.parametrize("change", [stale_readme, stale_csv, stale_log, stale_check_date])
def test_check_fails_when_a_source_has_changed(repo, capsys, change):
    assert export_json.main([]) == 0
    before = repo.export.read_bytes()
    change(repo)
    assert export_json.main(["--check"]) == 1
    assert "Run: python scripts/export_json.py" in capsys.readouterr().err
    assert repo.export.read_bytes() == before, "--check must not write"
    assert export_json.main([]) == 0 and export_json.main(["--check"]) == 0


def test_export_takes_no_date_from_the_clock(repo):
    """level2.py falls back to today when the page gives no check date; the export must not."""
    repo.docs.write_text("# Level 2 tracker\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="checked against CELLAR"):
        export_json.main([])
    repo.docs.unlink()
    with pytest.raises(SystemExit, match="checked against CELLAR"):
        export_json.main(["--check"])
    assert not repo.export.exists()


@pytest.mark.parametrize("line", [
    "- [Sample tool C](https://example.org/tool-c) No separator.",
    "- A bullet without a link.",
    "- [Back to the measures](#level-2-measures)",
    "#### A heading that is too deep",
])
def test_export_refuses_a_line_it_would_have_to_drop(repo, line):
    text = repo.readme.read_text(encoding="utf-8").replace("\n### Maintained", f"{line}\n\n### Maintained")
    repo.readme.write_text(text, encoding="utf-8")
    number = text.splitlines().index(line) + 1
    with pytest.raises(SystemExit, match=f"README.md, line {number}: neither a heading nor an entry"):
        export_json.main([])
    assert not repo.export.exists()


def test_export_refuses_a_readme_without_contents_and_a_citation_without_a_licence(repo):
    repo.citation.write_text('repository-code: "https://example.org/sample-list"\n', encoding="utf-8")
    with pytest.raises(SystemExit, match="CITATION.cff has no license"):
        export_json.main([])
    repo.readme.write_text("# Sample list\n\n## Tools\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="no ## Contents heading"):
        export_json.read_list(repo.readme.read_text(encoding="utf-8"))
