"""Make scripts/ importable, so the tests can exercise the Level 2 and CELLAR scripts offline.

The `repo` fixture gives the export, calendar and digest tests a small list and tracker of
their own, so that they never write to the repository's files.
"""

import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

SAMPLE_README = """\
# Sample list [![Awesome](https://awesome.re/badge.svg)](https://awesome.re)

> A sample list for the tests.

<!-- level2-status:start -->
<!-- level2-status:end -->

- **An introduction bullet.** Not an entry.

## Contents

- [Level 2 measures](#level-2-measures)
- [Tools](#tools)

## Level 2 measures

A note on the section.

- [Delegated Regulation (EU) 2025/1264](https://eur-lex.europa.eu/eli/reg_del/2025/1264/oj) - Sample act. Adopted 27 June 2025, in force 23 October 2025, applies from 1 January 2026.
- [Sample draft](https://example.org/draft) - Draft under [Regulation (EU) 2023/1114](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32023R1114). Submitted 13 June 2024; amended on 28 August 2025; not yet adopted.

## Tools

- [Sample tool A](https://example.org/tool-a) - A tool.

### Maintained by the curator

Disclosure: this one is maintained by the author of this list.

- [Sample tool B](https://example.org/tool-b) - Another tool.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).
"""


def sample_act(celex, regime="MiCAR", **fields):
    """One row of data/level2.csv for a made-up delegated regulation."""
    number = f"{celex[1:5]}/{int(celex[6:])}"
    row = {"regime": regime, "celex": celex, "act": f"Delegated Regulation (EU) {number}",
           "title": f"Commission Delegated Regulation (EU) {number} of 27 June 2025 supplementing Regulation (EU) "
                    "2023/1114 of the European Parliament and of the Council with regard to regulatory technical "
                    f"standards on sample subject {int(celex[6:])} (Text with EEA relevance)",
           "adopted": "2025-06-27", "entry_into_force": "2025-10-23", "applies_from": "", "applies_in_part_from": "",
           "in_force": "true", "end_of_validity": "", "eli": f"http://data.europa.eu/eli/reg_del/{number}/oj"}
    return {**row, **fields}


def sample_change(checked, celex, kind="changed", detail="adopted: 2025-06-26 -> 2025-06-27", regime="MiCAR"):
    """One row of data/level2-changes.csv."""
    act = f"Delegated Regulation (EU) {celex[1:5]}/{int(celex[6:])}"
    return {"checked": checked, "kind": kind, "regime": regime, "celex": celex, "act": act, "detail": detail}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A small list and tracker in tmp_path; the scripts read and write there instead of the repository.

    Checked against CELLAR on 8 November 2026. Its acts: one with a later date of application, one
    with an earlier one in part, one with none, one no longer in force, and one under DORA.
    """
    import deadlines  # here, not at the top: scripts/ is on the path only once this file has run
    import export_json
    import level2

    files = types.SimpleNamespace(
        folder=tmp_path, readme=tmp_path / "README.md", csv=tmp_path / "level2.csv",
        log=tmp_path / "level2-changes.csv", docs=tmp_path / "level2.md", export=tmp_path / "export.json",
        deadlines=tmp_path / "deadlines.md", citation=tmp_path / "CITATION.cff", checked="2026-11-08",
        act=sample_act, change=sample_change)
    for module, name, path in ((level2, "README_PATH", files.readme), (level2, "CSV_PATH", files.csv),
                               (level2, "LOG_PATH", files.log), (level2, "DOCS_PATH", files.docs),
                               (export_json, "EXPORT_PATH", files.export),
                               (export_json, "CITATION_PATH", files.citation),
                               (deadlines, "DEADLINES_PATH", files.deadlines)):
        monkeypatch.setattr(module, name, path)
    files.rows = [
        sample_act("32025R1264", applies_from="2027-01-01"),
        sample_act("32025R0002", applies_from="2026-01-01", applies_in_part_from="2025-11-01; 2026-11-08"),
        sample_act("32025R0003"),
        sample_act("32025R0004", applies_from="2027-06-01", in_force="false", end_of_validity="2026-06-30"),
        sample_act("32024R1774", regime="DORA", applies_from="2027-01-01"),
    ]
    files.entries = [
        sample_change("2026-10-25", "32025R0002"),
        sample_change("2026-11-01", "32024R1774", "in_force", "in force: false -> true", "DORA"),
        sample_change("2026-11-01", "32025R1264", "new", "adopted 2025-06-27, in force from 2025-10-23, in force: true"),
        sample_change("2026-11-08", "32025R0009", "removed", "no longer returned by CELLAR"),
    ]

    def write(rows=None, entries=None, checked=None, extra=()):
        """(Re)write the CSV, the change log and the tracker page."""
        files.rows = files.rows if rows is None else rows
        files.entries = files.entries if entries is None else entries
        files.checked = checked or files.checked
        files.csv.write_text(level2.to_csv(files.rows, extra), encoding="utf-8")
        files.log.write_text(level2.log_csv(files.entries), encoding="utf-8")
        files.docs.write_text(level2.render_docs(files.rows, files.checked, files.entries), encoding="utf-8")

    files.write = write
    files.readme.write_text(SAMPLE_README, encoding="utf-8")
    files.citation.write_text('license: CC0-1.0\nrepository-code: "https://example.org/sample-list"\n', encoding="utf-8")
    write()
    return files
