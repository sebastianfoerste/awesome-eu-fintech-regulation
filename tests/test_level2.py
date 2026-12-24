"""Offline checks on the Level 2 tracker: data/level2.csv, data/level2-changes.csv, docs/level2.md,
docs/changes.atom and the README status line.

The weekly workflow asks CELLAR for changes; that needs the network. These checks run
anywhere: the committed CSV and change log are well formed, the generated pages and feed still match
them, the hand-written Level 2 entries agree with the CSV, and the parsing, diffing and logging
logic and the weekly receipt behave on a fixed CELLAR answer.
"""

import datetime
import hashlib
import re
import types
import xml.etree.ElementTree as ET

import pytest

import cellar
import level2

ROWS, EXTRA = level2.read_csv()
README = level2.README_PATH.read_text(encoding="utf-8")
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ELI = "http://data.europa.eu/eli/"


def binding(celex, date="", date_type="", comment="", **fields):
    row = {"basic_celex": "32023R1114", "celex": celex, "type": level2.RESOURCE_TYPE + "REG_DEL",
           "eli": f"{ELI}reg_del/{celex[1:5]}/{int(celex[6:])}/oj", "in_force": "1", "adopted": "2025-06-27",
           "end_of_validity": "9999-12-31",
           "title": f"Commission Delegated Regulation (EU) {celex[1:5]}/{int(celex[6:])} of 27 June 2025 "
                    "supplementing Regulation (EU) 2023/1114 of the European Parliament and of the Council "
                    "with regard to regulatory technical standards specifying the minimum contents of the "
                    "liquidity  management policy (Text with EEA relevance)",
           "date": date, "date_type": date_type, "date_comment": comment}
    row.update(fields)
    return {key: value for key, value in row.items() if value}


ENTRY_INTO_FORCE = "{EV|http://publications.europa.eu/resource/authority/fd_335/EV} Date of entry into force"
APPLICATION = "{MA|http://publications.europa.eu/resource/authority/fd_335/MA} Date of application"


def test_pages_match_the_csv():
    assert level2.main(["check"]) == 0, "run: python scripts/level2.py render"


def test_csv_rows_are_well_formed():
    assert ROWS, "data/level2.csv is empty"
    keys = [(row["regime"], row["celex"]) for row in ROWS]
    assert len(keys) == len(set(keys)), "duplicate (regime, celex) rows"
    regimes = {regime.name for regime in level2.REGIMES}
    for row in ROWS:
        parts = cellar.CELEX.match(row["celex"])
        assert parts, row["celex"]
        assert row["regime"] in regimes, row["regime"]
        assert row["in_force"] in {"true", "false"}, row["celex"]
        assert ISO.match(row["adopted"]) and ISO.match(row["entry_into_force"]), row["celex"]
        assert row["adopted"] <= row["entry_into_force"], row["celex"]
        assert row["eli"].startswith(ELI), row["celex"]
        assert f"{parts['year']}/{int(parts['number'])}" in row["act"], (row["act"], row["celex"])


def test_csv_covers_micar_and_dora():
    counts = {name: sum(row["regime"] == name and row["in_force"] == "true" for row in ROWS)
              for name in ("MiCAR", "DORA")}
    assert counts["MiCAR"] > 0 and counts["DORA"] > 0, counts


def test_status_line_counts_match_the_csv():
    status = re.search(re.escape(level2.STATUS_START) + r"\n(.*)\n" + re.escape(level2.STATUS_END), README)[1]
    for regime in level2.REGIMES:
        stated = int(re.search(rf"\[{re.escape(regime.name)} (\d+)\]", status)[1])
        assert stated == sum(row["regime"] == regime.name and row["in_force"] == "true" for row in ROWS), regime.name


def test_annotated_readme_entries_agree_with_the_csv():
    by_celex = {row["celex"]: row for row in ROWS}
    checked = 0
    for line in level2.level2_section(README):
        eli = re.search(r"\(https://eur-lex\.europa\.eu/eli/([a-z_]+/\d{4}/\d+)", line)
        status = re.search(r"Adopted (\d{1,2} \w+ \d{4}), in force (\d{1,2} \w+ \d{4})", line)
        if not (eli and status):
            continue
        row = by_celex[cellar.celex_from_eli(eli[1])]
        assert (cellar.iso_date(status[1]), cellar.iso_date(status[2])) == (row["adopted"], row["entry_into_force"])
        checked += 1
    assert checked, "no dated EUR-Lex entry under Level 2 measures"


def test_parse_folds_dates_flags_and_titles():
    rows = level2.parse([
        binding("32025R1264", "2025-10-23", ENTRY_INTO_FORCE),
        binding("32025R1264", "2026-01-01", APPLICATION),
        binding("32025R1264", "2026-07-01", APPLICATION, "{MA/PART|x} Partial application"),
    ])
    assert len(rows) == 1
    row = rows[0]
    assert row["act"] == "Delegated Regulation (EU) 2025/1264"
    assert (row["entry_into_force"], row["applies_from"], row["applies_in_part_from"]) == \
        ("2025-10-23", "2026-01-01", "2026-07-01")
    assert row["in_force"] == "true" and row["end_of_validity"] == ""
    assert "  " not in row["title"]
    assert row["eli"] == f"{ELI}reg_del/2025/1264/oj"


def test_subject_drops_the_citation_and_the_supplementing_preamble():
    title = level2.parse([binding("32025R1264")])[0]["title"]
    assert level2.subject(title) == ("Regulatory technical standards specifying the minimum contents of the "
                                     "liquidity management policy")


@pytest.mark.parametrize("note", ["(Text with EEA relevance)", "(Text with EEA relevance.)",
                                  "(Text with EEA relevance. )"])
def test_subject_drops_every_form_of_the_eea_relevance_note(note):
    title = ("Commission Delegated Regulation (EU) 2017/568 of 24 May 2016 supplementing Directive 2014/65/EU of the "
             "European Parliament and of the Council with regard to regulatory technical standards for the admission "
             f"of financial instruments to trading on regulated markets {note}")
    assert level2.subject(title) == ("Regulatory technical standards for the admission of financial instruments to "
                                     "trading on regulated markets")


def test_tracker_subjects_carry_no_eea_relevance_note():
    assert "EEA relevance" not in level2.DOCS_PATH.read_text(encoding="utf-8")


def test_merge_keeps_hand_added_columns():
    fetched = [{"regime": "DORA", "celex": "32024R1774", "title": "new title"}]
    existing = [{"regime": "DORA", "celex": "32024R1774", "title": "old title", "what_it_fixes": "ICT risk"}]
    merged = level2.merge(fetched, existing, ["what_it_fixes"])
    assert merged == [{"regime": "DORA", "celex": "32024R1774", "title": "new title", "what_it_fixes": "ICT risk"}]


def tables(docs):
    """{regime: the table lines under its heading} from a rendered tracker page."""
    found, regime = {}, None
    for line in docs.splitlines():
        if line.startswith("## "):
            regime = line[3:]
        elif regime and line.startswith("|"):
            found.setdefault(regime, []).append(line)
    return found


def test_annotations_show_only_in_tables_that_fill_them_in():
    rows = level2.parse([binding("32025R1264", "2025-10-23", ENTRY_INTO_FORCE),
                         binding("32024R1503", "2024-06-19", ENTRY_INTO_FORCE),
                         binding("32024R1774", "2024-07-15", ENTRY_INTO_FORCE, basic_celex="32022R2554")])
    plain = level2.render_docs(rows, "2026-10-15")
    assert "What it fixes" not in plain and "Level 1 article" not in plain and "hand-written" not in plain

    by_celex = {row["celex"]: row for row in rows}
    by_celex["32025R1264"]["what_it_fixes"] = "Minimum contents of the |liquidity|\n  policy."
    by_celex["32024R1503"]["article"] = None  # csv.DictReader's value for a short row
    docs = level2.render_docs(rows, "2026-10-15")
    micar, dora = tables(docs)["MiCAR"], tables(docs)["DORA"]
    assert "| What it fixes |" in micar[0] and "Level 1 article" not in micar[0]
    assert "What it fixes" not in dora[0]
    assert r"Minimum contents of the \|liquidity\| policy." in next(line for line in micar if "2025/1264" in line)
    for table in (micar, dora):
        widths = {len(re.findall(r"(?<!\\)\|", line)) for line in table}
        assert len(widths) == 1, table
    assert "*What it fixes*, where a table has them, are hand-written notes, not CELLAR data." in docs


def test_annotation_columns_round_trip_through_the_csv(tmp_path):
    rows = level2.parse([binding("32025R1264", "2025-10-23", ENTRY_INTO_FORCE)])
    rows[0].update(article="Art. 45(7)(b)", what_it_fixes="Minimum contents of the liquidity policy.")
    path = tmp_path / "level2.csv"
    path.write_text(level2.to_csv(rows, ["article", "what_it_fixes"]), encoding="utf-8")
    read, extra = level2.read_csv(path)
    assert extra == ["article", "what_it_fixes"]
    assert read[0]["article"] == "Art. 45(7)(b)"
    assert "| Art. 45(7)(b) | Minimum contents of the liquidity policy. |" in level2.render_docs(read, "2026-10-15")


def test_guard_refuses_an_empty_answer_for_a_regime():
    with pytest.raises(SystemExit):
        level2.guard([], [{"regime": "MiCAR", "celex": "32025R1264"}])


def test_compare_reports_new_changed_and_removed_acts():
    old = level2.parse([binding("32025R1264", "2025-10-23", ENTRY_INTO_FORCE),
                        binding("32024R1503", "2024-06-19", ENTRY_INTO_FORCE)])
    new = level2.parse([binding("32025R1264", "2025-10-23", ENTRY_INTO_FORCE, in_force="0"),
                        binding("32026R0001", "2026-02-01", ENTRY_INTO_FORCE)])
    kinds = {(change.kind, change.celex) for change in level2.compare(old, new)}
    assert kinds == {("new", "32026R0001"), ("in_force", "32025R1264"), ("removed", "32024R1503")}
    body = level2.report(level2.compare(old, new), "2026-10-19")
    assert "### New acts (1)" in body and "### In-force flag changed (1)" in body
    assert "https://eur-lex.europa.eu/eli/reg_del/2026/1/oj" in body


def test_csv_round_trip_is_stable():
    assert level2.to_csv(ROWS, EXTRA) == level2.CSV_PATH.read_text(encoding="utf-8")


def test_compare_writes_empty_for_what_cellar_does_not_say_about_a_new_act():
    new = level2.parse([binding("32026R0001", in_force="", adopted="")])
    [change] = level2.compare([], new)
    assert change.detail == "adopted (empty), in force from (empty), in force: (empty)"


# The change log, data/level2-changes.csv.


def test_committed_log_agrees_with_the_tracker():
    """read_log() has already checked the form, the dates and their order."""
    checked = level2.checked_date(level2.DOCS_PATH.read_text(encoding="utf-8"))
    current = {(row["regime"], row["celex"]) for row in ROWS}
    last = {}
    for entry in level2.read_log():
        assert entry["checked"] <= checked, f"logged after the tracker's own check date: {entry}"
        last[entry["regime"], entry["celex"]] = entry["kind"]
    wrong = [key for key, kind in last.items() if (key in current) == (kind == "removed")]
    assert not wrong, f"acts whose last entry contradicts data/level2.csv: {wrong}"


def entry(checked, celex="32025R1264", kind="changed", detail="adopted: 2025-06-26 -> 2025-06-27", regime="MiCAR"):
    act = f"Delegated Regulation (EU) {celex[1:5]}/{int(celex[6:])}"
    return {"checked": checked, "kind": kind, "regime": regime, "celex": celex, "act": act, "detail": detail}


def write_log(path, entries):
    path.write_text(level2.log_csv(entries), encoding="utf-8")
    return path


def test_log_round_trips(tmp_path):
    entries = [entry("2026-11-01"), entry("2026-11-08", "32024R1503", "removed", 'a "quoted", detail')]
    assert level2.read_log(write_log(tmp_path / "log.csv", entries)) == entries
    assert level2.read_log(write_log(tmp_path / "header-only.csv", [])) == []


GOOD = "checked,kind,regime,celex,act,detail\n2026-11-08,new,MiCAR,32025R1264,Delegated Regulation (EU) 2025/1264,x\n"


@pytest.mark.parametrize("text, problem", [
    ("", "header"),
    (GOOD.replace("kind,", ""), "header"),
    (GOOD.replace(",x", ""), "line 2: .*columns"),
    (GOOD.replace(",x", ",x,y"), "line 2: .*columns"),
    (GOOD + "<<<<<<< HEAD\n", "line 3: .*columns"),
    (GOOD.replace("2026-11-08", "8 November 2026"), "line 2: .*date"),
    (GOOD.replace("2026-11-08", "2026-11-31"), "line 2: .*date"),
    (GOOD.replace("2026-11-08", "20261108"), "line 2: .*date"),
    (GOOD.replace("new", "added"), "line 2: .*kind"),
    (GOOD.replace("32025R1264", "2025/1264"), "line 2: .*CELEX"),
    (GOOD.replace(",x", ","), "line 2: .*empty"),
    (GOOD.replace(",x", ',"x\n\n## Not a section"'), "line 2: .*line break"),
    (GOOD + "2026-11-01,new,MiCAR,32024R1503,Delegated Regulation (EU) 2024/1503,x\n", "line 3: .*order"),
    (GOOD + GOOD.splitlines()[1] + "\n", "line 3: .*repeats"),
    (GOOD.rstrip("\n"), "form"),
])
def test_read_log_refuses_a_malformed_log(tmp_path, text, problem):
    path = tmp_path / "level2-changes.csv"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(SystemExit, match=problem):
        level2.read_log(path)


def test_read_log_refuses_a_missing_or_unreadable_log(tmp_path):
    with pytest.raises(SystemExit, match="missing"):
        level2.read_log(tmp_path / "level2-changes.csv")
    (tmp_path / "level2-changes.csv").write_bytes(b"\xff\xfe")
    with pytest.raises(SystemExit, match="UTF-8"):
        level2.read_log(tmp_path / "level2-changes.csv")


def test_page_lists_the_logged_changes_in_the_words_of_the_issue_body():
    old = level2.parse([binding("32025R1264", "2025-10-23", ENTRY_INTO_FORCE),
                        binding("32024R1503", "2024-06-19", ENTRY_INTO_FORCE)])
    new = level2.parse([binding("32025R1264", "2025-10-23", ENTRY_INTO_FORCE, in_force="0"),
                        binding("32026R0001", "2026-02-01", ENTRY_INTO_FORCE)])
    changes = level2.compare(old, new)
    docs = level2.render_docs(new, "2026-11-08", level2.unrecorded(changes, [], "2026-11-08"))
    section = docs[docs.index("## Changes recorded since 8 November 2026"):]
    assert "\n## " not in section, "the changes section is the last one on the page"
    bullets = [line for line in section.splitlines() if line.startswith("- ")]
    issue = [line for line in level2.report(changes, "2026-11-08").splitlines() if line.startswith("- ")]
    # The page knows a removed act only by its CELEX number, so that one link differs.
    assert bullets[:2] == issue[:2]
    assert bullets[2] == ("- MiCAR: [Delegated Regulation (EU) 2024/1503](https://eur-lex.europa.eu/legal-content/EN/"
                          "TXT/?uri=CELEX:32024R1503) (`32024R1503`): no longer returned by CELLAR")
    assert "New acts (1):" in section and "In-force flag changed (1):" in section


def test_page_has_no_changes_section_while_the_log_is_empty():
    assert "Changes recorded" not in level2.render_docs(ROWS, "2026-11-01", [])


def test_page_lists_every_change_since_the_date_in_the_heading():
    """Whole checks, newest first, until RECENT entries are shown; older ones stay in the CSV."""
    log = [entry(f"2026-{month:02d}-01", f"32025R{number:04d}")
           for month in (8, 9, 10) for number in range(1, level2.RECENT // 2 + 2)]
    docs = level2.render_docs(ROWS, "2026-11-01", log)
    assert "## Changes recorded since 1 September 2026" in docs
    dates = re.findall(r"^### Check of (.+)$", docs, re.M)
    assert dates == ["1 October 2026", "1 September 2026"]
    assert docs.count("adopted: 2025-06-26 -> 2025-06-27") == 2 * (level2.RECENT // 2 + 1)


@pytest.fixture
def tracker(tmp_path, monkeypatch):
    """A small tracker in tmp_path, a settable CELLAR answer and a settable date."""
    paths = {"CSV_PATH": "level2.csv", "LOG_PATH": "level2-changes.csv", "DOCS_PATH": "level2.md",
             "FEED_PATH": "changes.atom", "README_PATH": "README.md"}
    for name, filename in paths.items():
        monkeypatch.setattr(level2, name, tmp_path / filename)
    state = types.SimpleNamespace(answer=[], csv=level2.CSV_PATH, log=level2.LOG_PATH, docs=level2.DOCS_PATH,
                                  feed=level2.FEED_PATH, readme=level2.README_PATH, folder=tmp_path)

    def on(day):
        clock = type("Clock", (datetime.date,), {"today": classmethod(lambda cls: cls.fromisoformat(day))})
        monkeypatch.setattr(level2, "datetime", types.SimpleNamespace(date=clock))

    state.on = on
    monkeypatch.setattr(level2, "fetch", lambda: level2.parse(state.answer))
    monkeypatch.setattr(level2, "REGIMES", level2.REGIMES[:1])
    state.answer = [binding("32025R1264", "2025-10-23", ENTRY_INTO_FORCE)]
    state.csv.write_text(level2.to_csv(level2.parse(state.answer)), encoding="utf-8")
    write_log(state.log, [entry("2026-11-01", "32025R1264")])
    state.readme.write_text(f"{level2.STATUS_START}\n{level2.STATUS_END}\n\n## Level 2 measures\n", encoding="utf-8")
    on("2026-11-08")
    assert level2.main(["render"]) == 0
    return state


def test_update_appends_to_the_log_and_leaves_earlier_rows_alone(tracker):
    before = tracker.log.read_bytes()
    tracker.answer.append(binding("32026R0001", "2026-02-01", ENTRY_INTO_FORCE))
    assert level2.main(["update"]) == 0
    first = tracker.log.read_bytes()
    assert first.startswith(before) and len(first) > len(before)

    tracker.on("2026-11-15")
    tracker.answer[0]["in_force"] = "0"
    assert level2.main(["update"]) == 0
    assert tracker.log.read_bytes().startswith(first)
    assert [(row["checked"], row["kind"], row["celex"]) for row in level2.read_log(tracker.log)] == [
        ("2026-11-01", "changed", "32025R1264"), ("2026-11-08", "new", "32026R0001"),
        ("2026-11-15", "in_force", "32025R1264")]
    assert "in force: true -> false" in tracker.docs.read_text(encoding="utf-8")
    assert level2.main(["check"]) == 0


def test_update_without_changes_leaves_the_log_alone(tracker):
    before = tracker.log.read_bytes()
    assert level2.main(["update"]) == 0
    assert tracker.log.read_bytes() == before


@pytest.mark.parametrize("day", ["2026-11-08", "2026-11-09"])
def test_repeating_an_update_does_not_log_a_change_twice(tracker, day):
    """As after an interrupted run, or when the CSV is restored but the log is not."""
    old = tracker.csv.read_bytes()
    tracker.answer.append(binding("32026R0001", "2026-02-01", ENTRY_INTO_FORCE))
    assert level2.main(["update"]) == 0
    logged = tracker.log.read_bytes()
    tracker.csv.write_bytes(old)
    tracker.on(day)
    assert level2.main(["update"]) == 0
    assert tracker.log.read_bytes() == logged


def test_a_change_that_comes_back_is_logged_again(tracker):
    """In force, not in force, in force, not in force: the last entry says the same as the first and still counts."""
    for day, flag in (("2026-11-08", "0"), ("2026-11-15", "1"), ("2026-11-22", "0")):
        tracker.on(day)
        tracker.answer[0]["in_force"] = flag
        assert level2.main(["update"]) == 0
    details = [row["detail"] for row in level2.read_log(tracker.log)[1:]]
    assert details == ["in force: true -> false", "in force: false -> true", "in force: true -> false"]


def test_first_update_without_a_csv_logs_nothing(tracker):
    """With nothing to compare against, the acts CELLAR returns are the starting point, not changes."""
    tracker.csv.unlink()
    write_log(tracker.log, [])
    assert level2.main(["update"]) == 0
    assert level2.read_log(tracker.log) == [] and len(level2.read_csv(tracker.csv)[0]) == 1


def test_update_changes_nothing_when_the_log_cannot_take_another_row(tracker):
    tracker.answer.append(binding("32026R0001", "2026-02-01", ENTRY_INTO_FORCE))
    files = [tracker.csv, tracker.docs, tracker.feed, tracker.readme]
    before = [path.read_bytes() for path in files]

    tracker.on("2026-10-31")  # a wrong clock would put the new row before the last one
    with pytest.raises(SystemExit, match="2026-11-01"):
        level2.main(["update"])
    tracker.on("2026-11-08")
    tracker.log.write_text("not a log\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="header"):
        level2.main(["update"])
    assert [path.read_bytes() for path in files] == before
    assert tracker.log.read_text(encoding="utf-8") == "not a log\n"


def test_update_changes_nothing_when_the_log_would_refuse_the_new_row(tracker):
    """Otherwise `update` would write a log that every later command, itself included, stops at."""
    act = binding("32026D0001", title="Commission Implementing Decision (EU) 2026/1 of 1 February 2026 on a register")
    tracker.answer.append({**act, "celex": "32026D0001(01)"})
    files = [tracker.csv, tracker.log, tracker.docs, tracker.feed, tracker.readme]
    before = [path.read_bytes() for path in files]
    with pytest.raises(SystemExit, match=r"Implementing Decision \(EU\) 2026/1.*CELEX"):
        level2.main(["update"])
    assert [path.read_bytes() for path in files] == before
    assert level2.main(["check"]) == 0


def test_check_fails_when_the_changes_section_is_stale(tracker, capsys):
    assert level2.main(["check"]) == 0
    write_log(tracker.log, [*level2.read_log(tracker.log), entry("2026-11-08", "32024R1503", "removed", "gone")])
    assert level2.main(["check"]) == 1
    assert "level2.md" in capsys.readouterr().err
    assert level2.main(["render"]) == 0 and level2.main(["check"]) == 0


# The Atom feed, docs/changes.atom.

ATOM = f"{{{level2.ATOM}}}"


def feed_entries(text):
    """[{"id", "title", "updated", "summary", "link"}] of a feed, in its order."""
    return [{**{tag: item.findtext(ATOM + tag) for tag in ("id", "title", "updated", "summary")},
             "link": item.find(ATOM + "link").get("href")}
            for item in ET.fromstring(text).findall(ATOM + "entry")]


def test_committed_feed_has_an_entry_for_each_recent_change():
    text = level2.FEED_PATH.read_text(encoding="utf-8")
    feed = ET.fromstring(text)
    assert feed.tag == ATOM + "feed"
    assert feed.findtext(ATOM + "id") and feed.findtext(ATOM + "title") and feed.findtext(f"{ATOM}author/{ATOM}name")
    links = {link.get("rel"): link.get("href") for link in feed.findall(ATOM + "link")}
    assert links["self"].endswith("/main/" + level2.FEED_PATH.relative_to(level2.ROOT).as_posix())
    checked = level2.checked_date(level2.DOCS_PATH.read_text(encoding="utf-8"))
    assert feed.findtext(ATOM + "updated") == f"{checked}T00:00:00Z"

    logged = [row for _, rows in level2.recent(level2.read_log()) for row in rows]
    entries = feed_entries(text)
    assert [(item["updated"], item["summary"]) for item in entries] == \
        [(f"{row['checked']}T00:00:00Z", f"{row['celex']}: {row['detail']}") for row in logged]
    assert len({item["id"] for item in entries}) == len(entries), "entry IDs must be unique"


def test_feed_entry_spells_out_its_log_row():
    rows = level2.parse([binding("32017R0568", basic_celex="32014L0065")])
    log = [entry("2026-11-08", "32017R0568", "in_force", 'in force: true -> false, "a" < b & c', "MiFID II"),
           entry("2026-11-08", "32024R1503", "removed", "no longer returned by CELLAR")]
    first, second = feed_entries(level2.render_feed(rows, "2026-11-15", log))
    assert first == {
        "id": "tag:github.com,2026:sebastianfoerste/awesome-eu-fintech-regulation/level2-changes/"
              "2026-11-08/mifid-ii/32017R0568/in_force",
        "title": "MiFID II: Delegated Regulation (EU) 2017/568: in-force flag changed",
        "updated": "2026-11-08T00:00:00Z",
        "summary": '32017R0568: in force: true -> false, "a" < b & c',
        "link": "https://eur-lex.europa.eu/eli/reg_del/2017/568/oj"}
    assert second["link"].endswith("?uri=CELEX:32024R1503"), "an act the tracker no longer has is linked by CELEX"


def test_every_kind_of_change_has_a_feed_title():
    assert level2.FEED_KINDS.keys() == level2.KINDS.keys()


def test_feed_lists_the_same_checks_as_the_page():
    log = [entry(f"2026-{month:02d}-01", f"32025R{number:04d}")
           for month in (8, 9, 10) for number in range(1, level2.RECENT // 2 + 2)]
    dates = [item["updated"][:10] for item in feed_entries(level2.render_feed(ROWS, "2026-11-01", log))]
    assert dates == ["2026-10-01"] * (level2.RECENT // 2 + 1) + ["2026-09-01"] * (level2.RECENT // 2 + 1)


def test_feed_without_changes_is_dated_by_the_check():
    text = level2.render_feed(ROWS, "2026-11-01", [])
    assert feed_entries(text) == []
    assert ET.fromstring(text).findtext(ATOM + "updated") == "2026-11-01T00:00:00Z"


def test_feed_entries_stay_the_same_when_later_updates_add_more(tracker):
    """Two updates on one day can log the same kind of change for one act; the IDs still differ and hold."""
    seen = feed_entries(tracker.feed.read_text(encoding="utf-8"))
    for day, adopted in (("2026-11-08", "2025-06-28"), ("2026-11-08", "2025-06-29"), ("2026-11-15", "2025-06-30")):
        tracker.on(day)
        tracker.answer[0]["adopted"] = adopted
        assert level2.main(["update"]) == 0
        entries = feed_entries(tracker.feed.read_text(encoding="utf-8"))
        assert len(entries) == len(seen) + 1 and all(item in entries for item in seen)
        assert len({item["id"] for item in entries}) == len(entries)
        seen = entries
    assert sum(item["id"].endswith("/2026-11-08/micar/32025R1264/changed/2") for item in seen) == 1
    assert level2.main(["check"]) == 0


def test_render_does_not_date_the_feed_by_the_clock(tracker):
    before = tracker.feed.read_bytes()
    tracker.on("2027-03-01")
    assert level2.main(["render"]) == 0
    assert tracker.feed.read_bytes() == before


def test_check_fails_when_the_feed_is_stale_or_missing(tracker, capsys):
    good = tracker.feed.read_text(encoding="utf-8")
    tracker.feed.write_text(good.replace("metadata changed", "amended"), encoding="utf-8")
    assert level2.main(["check"]) == 1
    assert "Out of date: changes.atom." in capsys.readouterr().err
    tracker.feed.unlink()
    assert level2.main(["check"]) == 1
    assert "Out of date: changes.atom." in capsys.readouterr().err
    assert level2.main(["render"]) == 0 and level2.main(["check"]) == 0
    assert tracker.feed.read_text(encoding="utf-8") == good


def test_page_links_the_feed():
    assert f"[Atom feed]({level2.FEED_URL})" in level2.render_docs(ROWS, "2026-11-01")


# The weekly watch: `diff`, its issue body and its receipt.


def test_receipt_of_a_run_that_finds_no_difference(tracker):
    report, summary = tracker.folder / "report.md", tracker.folder / "summary.md"
    assert level2.main(["diff", "--report", str(report), "--summary", str(summary)]) == 0
    text = summary.read_text(encoding="utf-8")
    assert not report.exists()
    assert "Level 2 watch, 8 November 2026" in text
    assert f"`{hashlib.sha256(tracker.csv.read_bytes()).hexdigest()}`" in text
    assert "| MiCAR, Regulation (EU) 2023/1114 | 1 |" in text
    assert "**Result:** CELLAR matches `data/level2.csv`." in text
    assert "metadata only" in text and "not a legal check" in text


def test_receipt_counts_the_acts_of_each_regime():
    fetched = level2.parse([binding("32025R1264"), binding("32024R1503"),
                            binding("32024R1774", basic_celex="32022R2554")])
    text = level2.receipt(fetched, "CELLAR matches `data/level2.csv`.", "2026-11-08")
    counts = re.findall(r"^\| (.+), (?:Regulation|Directive) .+ \| (\d+) \|$", text, re.M)
    assert counts == [("MiCAR", "2"), ("DORA", "1"), ("MiFID II", "0"), ("PSD2", "0"), ("AI Act", "0")]


@pytest.mark.parametrize("added, result", [(1, "1 difference"), (2, "2 differences")])
def test_receipt_counts_the_differences(tracker, added, result):
    summary = tracker.folder / "summary.md"
    summary.write_text("written earlier in the same step\n", encoding="utf-8")
    tracker.answer += [binding(f"32026R000{number}", "2026-02-01", ENTRY_INTO_FORCE) for number in range(1, added + 1)]
    assert level2.main(["diff", "--summary", str(summary)]) == 0
    text = summary.read_text(encoding="utf-8")
    assert text.startswith("written earlier in the same step\n### Level 2 watch")
    assert f"**Result:** {result} between CELLAR and `data/level2.csv`" in text
    assert f"| MiCAR, Regulation (EU) 2023/1114 | {1 + added} |" in text


def test_receipt_gives_no_result_when_the_answer_is_not_trusted(tracker):
    report, summary = tracker.folder / "report.md", tracker.folder / "summary.md"
    tracker.answer = []
    with pytest.raises(SystemExit, match="no acts for MiCAR"):
        level2.main(["diff", "--report", str(report), "--summary", str(summary)])
    text = summary.read_text(encoding="utf-8")
    assert "| MiCAR, Regulation (EU) 2023/1114 | 0 |" in text
    assert "**Result:** none. CELLAR returned no acts for MiCAR; not trusting that answer." in text
    assert not report.exists()


def test_diff_ignores_an_empty_summary_path(tracker, monkeypatch):
    """`--summary "$GITHUB_STEP_SUMMARY"` outside GitHub Actions."""
    monkeypatch.chdir(tracker.folder)
    before = sorted(tracker.folder.iterdir())
    assert level2.main(["diff", "--summary", ""]) == 0
    assert sorted(tracker.folder.iterdir()) == before


def test_a_malformed_log_does_not_stop_the_weekly_watch(tracker, capsys):
    report, summary = tracker.folder / "report.md", tracker.folder / "summary.md"
    tracker.answer.append(binding("32026R0001", "2026-02-01", ENTRY_INTO_FORCE))
    tracker.log.write_text("<<<<<<< HEAD\n", encoding="utf-8")
    assert level2.main(["diff", "--report", str(report), "--summary", str(summary)]) == 0
    assert "### New acts (1)" in report.read_text(encoding="utf-8")
    assert "level2-changes.csv" in capsys.readouterr().err
    assert "**Change log:** level2-changes.csv" in summary.read_text(encoding="utf-8")


def test_diff_changes_no_tracked_file(tracker):
    files = [tracker.csv, tracker.log, tracker.docs, tracker.feed, tracker.readme]
    before = [path.read_bytes() for path in files]
    tracker.answer.append(binding("32026R0001", "2026-02-01", ENTRY_INTO_FORCE))
    assert level2.main(["diff", "--summary", str(tracker.folder / "summary.md")]) == 0
    assert [path.read_bytes() for path in files] == before
