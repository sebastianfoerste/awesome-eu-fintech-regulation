"""Level 2 tracker: the Commission's delegated and implementing acts under each Level 1 act.

CELLAR, the EU Publications Office's metadata service, records which act each EU act
is based on, its dates and whether it is in force. This script asks CELLAR for the
delegated and implementing acts based on the five Level 1 acts this list covers, keeps
them in data/level2.csv, records what each update changed in data/level2-changes.csv, and
renders docs/level2.md, the Atom feed docs/changes.atom and the status line at the top of
README.md from the two files. It reads metadata only and interprets nothing.

    python scripts/level2.py update   query CELLAR, rewrite the CSV, log the changes, re-render pages and feed
    python scripts/level2.py render   re-render both pages and the feed after editing data/level2.csv
    python scripts/level2.py check    exit 1 if a page or the feed no longer matches the CSV files (offline)
    python scripts/level2.py diff     list what CELLAR now says differently from the CSV

The change log only grows: `update` adds rows at its end and never rewrites one.

Columns added to the CSV by hand survive `update`. Two of them are shown in the tracker once
filled in: `article` (the Level 1 provision an act is adopted under) and `what_it_fixes`
(one line on what the act specifies).
"""

import argparse
import csv
import datetime
import hashlib
import io
import itertools
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter, namedtuple
from pathlib import Path

import cellar

ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = ROOT / "data" / "level2.csv"
LOG_PATH = ROOT / "data" / "level2-changes.csv"
DOCS_PATH = ROOT / "docs" / "level2.md"
FEED_PATH = ROOT / "docs" / "changes.atom"
README_PATH = ROOT / "README.md"

REPO = "sebastianfoerste/awesome-eu-fintech-regulation"
REPO_URL = f"https://github.com/{REPO}"
FEED_URL = f"https://raw.githubusercontent.com/{REPO}/main/docs/changes.atom"
FEED_ID = f"tag:github.com,2026:{REPO}/level2-changes"  # never change it: feed readers know entries by their IDs
ATOM = "http://www.w3.org/2005/Atom"

Regime = namedtuple("Regime", "name celex citation")
REGIMES = (
    Regime("MiCAR", "32023R1114", "Regulation (EU) 2023/1114"),
    Regime("DORA", "32022R2554", "Regulation (EU) 2022/2554"),
    Regime("MiFID II", "32014L0065", "Directive 2014/65/EU"),
    Regime("PSD2", "32015L2366", "Directive (EU) 2015/2366"),
    Regime("AI Act", "32024R1689", "Regulation (EU) 2024/1689"),
)
NOTES = {
    "MiFID II": "Acts based only on Regulation (EU) No 600/2014 (MiFIR) are not listed.",
}
RESOURCE_TYPE = "http://publications.europa.eu/resource/authority/resource-type/"
TYPES = {
    "REG_DEL": "Delegated Regulation",
    "REG_IMPL": "Implementing Regulation",
    "DIR_DEL": "Delegated Directive",
    "DIR_IMPL": "Implementing Directive",
    "DEC_DEL": "Delegated Decision",
    "DEC_IMPL": "Implementing Decision",
}
COLUMNS = ["regime", "celex", "act", "title", "adopted", "entry_into_force", "applies_from",
           "applies_in_part_from", "in_force", "end_of_validity", "eli"]
# Columns added to the CSV by hand that the tracker shows, in any table where one act has them filled in.
ANNOTATIONS = {"article": "Level 1 article", "what_it_fixes": "What it fixes"}

STATUS_START = "<!-- level2-status:start -->"
STATUS_END = "<!-- level2-status:end -->"
CHECKED = re.compile(r"^Checked against CELLAR on (?P<date>\d{1,2} [A-Z][a-z]+ \d{4})\.$", re.M)
PENDING = re.compile(r"; not yet adopted\.$")

CITATION = re.compile(r"^Commission ((?:Delegated|Implementing) (?:Regulation|Directive|Decision) "
                      r"\([^)]+\) (?:No )?\d+/\d+)")
SUBJECT_PREFIX = re.compile(r"^Commission (?:Delegated|Implementing) (?:Regulation|Directive|Decision) "
                            r"\([^)]+\) (?:No )?\d+/\d+ of \d{1,2} \w+ \d{4},? ")
# Official titles end in "(Text with EEA relevance)", "(... relevance.)" or "(... relevance. )".
EEA_RELEVANCE = re.compile(r"\s*\(Text with EEA relevance\.?\s*\)\.?$")
# Applied in order, at most one: drop the 'supplementing <Level 1 act> ...' preamble so the
# subject starts where the title says what the act does. Titles that match none stay whole.
LEVEL1_REFERENCE = r".*?of the European Parliament and of the Council(?: on [^,]*?)?,? "
SUBJECT_PREAMBLES = (
    (re.compile(r"^laying down (implementing technical standards) for the application of "
                + LEVEL1_REFERENCE + r"(with regard to|as regards) "), r"\1 \2 "),
    (re.compile(r"^laying down (implementing technical standards) (with regard to|as regards) "), r"\1 \2 "),
    (re.compile(r"^(?:on )?(?:supplementing|laying down the rules for the application of) "
                + LEVEL1_REFERENCE + r"(?:with regard to|as regards|by) "), ""),
)

Change = namedtuple("Change", "kind regime celex act url detail")
KINDS = {"new": "New acts", "in_force": "In-force flag changed", "changed": "Other changes",
         "removed": "No longer returned by CELLAR"}
FEED_KINDS = {"new": "new act", "in_force": "in-force flag changed", "changed": "metadata changed",
              "removed": "no longer returned by CELLAR"}
LOG_COLUMNS = ["checked", "kind", "regime", "celex", "act", "detail"]
RECENT = 20  # the tracker page and the feed show whole checks, newest first, until they list this many changes


def query(regimes=REGIMES):
    basics = " ".join(f'"{regime.celex}"^^xsd:string' for regime in regimes)
    types = " ".join(f"<{RESOURCE_TYPE}{code}>" for code in TYPES)
    return cellar.PREFIXES + f"""
SELECT ?basic_celex ?celex ?type ?eli ?in_force ?adopted ?end_of_validity ?title ?date ?date_type ?date_comment
WHERE {{
  VALUES ?basic_celex {{ {basics} }}
  VALUES ?type {{ {types} }}
  ?basic cdm:resource_legal_id_celex ?basic_celex .
  ?work cdm:resource_legal_based_on_resource_legal ?basic ;
        cdm:resource_legal_id_celex ?celex ;
        cdm:work_has_resource-type ?type .
  OPTIONAL {{ ?work cdm:resource_legal_eli ?eli }}
  OPTIONAL {{ ?work cdm:resource_legal_in-force ?in_force }}
  OPTIONAL {{ ?work cdm:work_date_document ?adopted }}
  OPTIONAL {{ ?work cdm:resource_legal_date_end-of-validity ?end_of_validity }}
  OPTIONAL {{
    ?expression cdm:expression_belongs_to_work ?work ;
                cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> ;
                cdm:expression_title ?title .
  }}
  OPTIONAL {{
{cellar.DATES_PATTERN}
  }}
}}
"""


def parse(rows, regimes=REGIMES):
    """Fold CELLAR's one-row-per-date results into one CSV row per regime and act."""
    names = {regime.celex: regime.name for regime in regimes}
    acts = {}
    for row in rows:
        act = acts.setdefault((names[row["basic_celex"]], row["celex"]), {"dates": {}})
        for field in ("type", "eli", "in_force", "adopted", "end_of_validity", "title"):
            if row.get(field):
                act.setdefault(field, set()).add(row[field])
        if row.get("date"):
            kind = cellar.date_kind(row.get("date_type"), row.get("date_comment"))
            act["dates"].setdefault(kind, set()).add(row["date"])
    return sort_rows(record(regime, celex, act) for (regime, celex), act in acts.items())


def record(regime, celex, act):
    def first(field):  # CELLAR should return one value; pick the same one every run if not
        return min(act.get(field, {""}))

    dates = act["dates"]
    entry = dates.get("EV") or dates.get("")  # one act has its only date unannotated
    flags = {cellar.boolean(value) for value in act.get("in_force", ())}
    title = " ".join(first("title").split())
    end = first("end_of_validity")
    return {
        "regime": regime,
        "celex": celex,
        "act": citation(title, first("type"), celex),
        "title": title,
        "adopted": first("adopted"),
        "entry_into_force": min(entry) if entry else "",
        "applies_from": "; ".join(sorted(dates.get("MA", ()))),
        "applies_in_part_from": "; ".join(sorted(dates.get("MA/PART", ()))),
        "in_force": flags.pop() if len(flags) == 1 else "",
        "end_of_validity": "" if end == "9999-12-31" else end,
        "eli": first("eli"),
    }


def citation(title, type_uri, celex):
    """'Delegated Regulation (EU) 2025/1264', from the official title where it has one."""
    if match := CITATION.match(title):
        return match[1]
    parts = cellar.CELEX.match(celex)
    return f"{TYPES[type_uri.rsplit('/', 1)[-1]]} (EU) {parts['year']}/{int(parts['number'])}"


def sort_rows(rows):
    order = {regime.name: index for index, regime in enumerate(REGIMES)}

    def key(row):
        parts = cellar.CELEX.match(row["celex"])
        year, number = (int(parts["year"]), int(parts["number"])) if parts else (0, 0)
        return order.get(row["regime"], len(order)), year, number, row["celex"]

    return sorted(rows, key=key)


def read_csv(path=CSV_PATH):
    """The rows, and the names of any columns that did not come from CELLAR."""
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
    return rows, [column for column in reader.fieldnames or [] if column not in COLUMNS]


def to_csv(rows, extra=()):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=COLUMNS + list(extra), lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def merge(fetched, existing, extra):
    """CELLAR's columns from `fetched`, hand-added columns from `existing`."""
    kept = {(row["regime"], row["celex"]): row for row in existing}
    return [{**row, **{column: kept.get((row["regime"], row["celex"]), {}).get(column, "") for column in extra}}
            for row in fetched]


def guard(fetched, existing):
    """Refuse to treat an empty CELLAR answer as every act having disappeared."""
    for regime in REGIMES:
        had = any(row["regime"] == regime.name for row in existing)
        if had and not any(row["regime"] == regime.name for row in fetched):
            raise SystemExit(f"CELLAR returned no acts for {regime.name}; not trusting that answer.")


def compare(old, new):
    """What `new` (CELLAR now) says differently from `old` (the CSV), CELLAR's columns only."""
    before = {(row["regime"], row["celex"]): row for row in old}
    after = {(row["regime"], row["celex"]): row for row in new}
    changes = []
    for key in after.keys() - before.keys():
        row = after[key]
        adopted, start, flag = (row[column] or "(empty)" for column in ("adopted", "entry_into_force", "in_force"))
        detail = f"adopted {adopted}, in force from {start}, in force: {flag}"
        changes.append(Change("new", *key, row["act"], eurlex(row), detail))
    for key in before.keys() - after.keys():
        row = before[key]
        changes.append(Change("removed", *key, row["act"], eurlex(row), "no longer returned by CELLAR"))
    for key in before.keys() & after.keys():
        old_row, new_row = before[key], after[key]
        fields = [column for column in COLUMNS if old_row.get(column, "") != new_row.get(column, "")]
        if "in_force" in fields:
            detail = f"in force: {old_row['in_force'] or '(empty)'} -> {new_row['in_force'] or '(empty)'}"
            changes.append(Change("in_force", *key, new_row["act"], eurlex(new_row), detail))
        if others := [field for field in fields if field != "in_force"]:
            detail = "; ".join(f"{field}: {old_row.get(field) or '(empty)'} -> {new_row.get(field) or '(empty)'}"
                               for field in others)
            changes.append(Change("changed", *key, new_row["act"], eurlex(new_row), detail))
    kinds = list(KINDS)
    order = {regime.name: index for index, regime in enumerate(REGIMES)}
    return sorted(changes, key=lambda change: (kinds.index(change.kind), order.get(change.regime, 99), change.celex))


def by_kind(changes):
    """('New acts (2)', one bullet per act) for each kind of change there is; the issue and the page share it."""
    for kind, heading in KINDS.items():
        if items := [change for change in changes if change.kind == kind]:
            yield (f"{heading} ({len(items)})",
                   [f"- {c.regime}: [{c.act}]({c.url}) (`{c.celex}`): {c.detail}" for c in items])


def report(changes, today):
    """The body of the level2-update issue."""
    lines = [f"CELLAR, the EU Publications Office's metadata service, no longer matches "
             f"`data/level2.csv` (weekly check, {today}).", ""]
    for heading, bullets in by_kind(changes):
        lines += [f"### {heading}", "", *bullets, ""]
    lines.append("To update: run `python scripts/level2.py update`, review the diff of `data/level2.csv` and the "
                 "rows added to `data/level2-changes.csv`, and open a pull request that closes this issue. Until "
                 "then, the weekly check rewrites this issue's body.")
    return "\n".join(lines) + "\n"


def receipt(fetched, result, today, log_problem=""):
    """What the weekly watch adds to its job summary, whether or not it found a difference."""
    lines = [
        f"### Level 2 watch, {cellar.long_date(today)}",
        "",
        "| Level 1 act | Acts CELLAR returned |",
        "|---|--:|",
        *(f"| {regime.name}, {regime.citation} | {sum(row['regime'] == regime.name for row in fetched)} |"
          for regime in REGIMES),
        "",
        f"**Result:** {result}",
        "",
        f"SHA-256 of the `data/level2.csv` compared: `{hashlib.sha256(CSV_PATH.read_bytes()).hexdigest()}`",
        "",
    ]
    if log_problem:
        lines += [f"**Change log:** {log_problem}", ""]
    lines.append("This run compared metadata only. It is not a legal check: it says nothing about what an act means, "
                 "and drafts and ESA reports are not in CELLAR.")
    return "\n".join(lines) + "\n"


def add_to_summary(path, text):
    with open(path, "a", encoding="utf-8") as handle:  # GitHub's convention: a step adds to its summary file
        handle.write(text)


def log_csv(entries):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=LOG_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(entries)
    return out.getvalue()


def read_log(path=LOG_PATH):
    """The change log's rows, oldest first. Refuses a log `update` could not have written."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SystemExit(f"{path.name} is missing; restore it from git.") from None
    except UnicodeDecodeError:
        raise SystemExit(f"{path.name} is not UTF-8 text.") from None
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error as error:
        raise SystemExit(f"{path.name} is not readable as CSV: {error}") from None
    if not rows or rows[0] != LOG_COLUMNS:
        raise SystemExit(f"{path.name}: the header should be {','.join(LOG_COLUMNS)}")
    entries = []
    for number, row in enumerate(rows[1:], start=2):
        entry = dict(zip(LOG_COLUMNS, row))
        if problem := row_problem(entry, len(row), entries):
            raise SystemExit(f"{path.name}, line {number}: {problem}")
        entries.append(entry)
    if text != log_csv(entries):
        raise SystemExit(f"{path.name} is not in the form scripts/level2.py writes (quoting, blank lines, "
                         "or no line break at the end).")
    return entries


def row_problem(entry, width, earlier):
    """What is wrong with one row of the change log, given the rows before it; None if nothing is."""
    if width != len(LOG_COLUMNS):
        return f"{width} columns instead of {len(LOG_COLUMNS)}"
    if not real_date(entry["checked"]):
        return f"{entry['checked']!r} is not a date in the form 2026-11-01"
    if entry["kind"] not in KINDS:
        return f"{entry['kind']!r} is not a kind of change ({', '.join(KINDS)})"
    if not cellar.CELEX.match(entry["celex"]):
        return f"{entry['celex']!r} is not a CELEX number in the form 32025R1264"
    if empty := [column for column in LOG_COLUMNS if not entry[column].strip()]:
        return f"empty {', '.join(empty)}"
    if any(len(value.splitlines()) > 1 for value in entry.values()):
        return "a line break inside a column"
    if earlier and entry["checked"] < earlier[-1]["checked"]:
        return "out of date order"
    if entry in earlier:
        return "repeats an earlier row"
    return None


def real_date(text):
    try:
        return datetime.date.fromisoformat(text).isoformat() == text  # fromisoformat also reads 20261101
    except ValueError:
        return False


def unrecorded(changes, log, today):
    """Log rows for `changes`, without those an act's latest entries already state.

    An act cannot go from the same old value to the same new value twice in a row, so such a repeat
    means that an earlier `update` wrote the log and the CSV was not saved or was restored.
    """
    latest = {}
    for entry in log:
        entries = latest.setdefault((entry["regime"], entry["celex"]), [])
        if entries and entries[0]["checked"] != entry["checked"]:
            entries.clear()
        entries.append(entry)
    recorded = {(*key, entry["kind"], entry["detail"]) for key, entries in latest.items() for entry in entries}
    return [{"checked": today, "kind": change.kind, "regime": change.regime, "celex": change.celex,
             "act": change.act, "detail": change.detail}
            for change in changes if (change.regime, change.celex, change.kind, change.detail) not in recorded]


def append_log(entries, path=LOG_PATH):
    with open(path, "a", newline="", encoding="utf-8") as handle:
        csv.DictWriter(handle, fieldnames=LOG_COLUMNS, lineterminator="\n").writerows(entries)


def eurlex(row):
    if match := re.match(r"^https?://data\.europa\.eu/eli/(.+)$", row.get("eli", "")):
        return f"https://eur-lex.europa.eu/eli/{match[1]}"
    return f"https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{row['celex']}"


def subject(title):
    """The official title without the act's own citation and the 'supplementing ...' preamble."""
    text = SUBJECT_PREFIX.sub("", EEA_RELEVANCE.sub("", title), count=1)
    for pattern, replacement in SUBJECT_PREAMBLES:
        if pattern.match(text):
            text = pattern.sub(replacement, text, count=1)
            break
    text = text.rstrip(" .")
    return text[:1].upper() + text[1:]


def anchor(heading):
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def cell(text):
    return text.replace("|", r"\|")


def applies(row):
    dates = [(date, "") for date in row["applies_from"].split("; ") if date]
    dates += [(date, " (in part)") for date in row["applies_in_part_from"].split("; ") if date]
    return "; ".join(f"{date}{suffix}" for date, suffix in sorted(dates)) or "–"


def ended(row):
    return row["end_of_validity"] or "–"


def annotated(rows):
    """The ANNOTATIONS columns that at least one of `rows` fills in."""
    return [column for column in ANNOTATIONS if any((row.get(column) or "").strip() for row in rows)]


def table(rows, last, value):
    """One tracker table: act, subject, any annotations its rows fill in, dates, and a last column."""
    notes = annotated(rows)
    headers = ["Act", "Subject (from the official title)", *(ANNOTATIONS[column] for column in notes),
               "Adopted", "In force from", last]
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for row in rows:
        cells = [f"[{row['act']}]({eurlex(row)})", cell(subject(row["title"])),
                 *(cell(" ".join((row.get(column) or "").split())) for column in notes),
                 row["adopted"], row["entry_into_force"], value(row)]
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def recent(log):
    """[(date, that check's log rows)], newest check first: whole checks only, until they hold RECENT rows."""
    checks, shown = [], 0
    for date, entries in itertools.groupby(reversed(log), key=lambda entry: entry["checked"]):
        if shown >= RECENT:
            break
        checks.append((date, list(entries)[::-1]))
        shown += len(checks[-1][1])
    return checks


def logged_changes(entries, rows):
    """Log rows as Changes, each linked to the act as the tracker has it, or by CELEX number if it no longer does."""
    tracked = {(row["regime"], row["celex"]): row for row in rows}
    return [Change(entry["kind"], entry["regime"], entry["celex"], entry["act"],
                   eurlex(tracked.get((entry["regime"], entry["celex"]), entry)), entry["detail"])
            for entry in entries]


def render_changes(log, rows):
    """The page's last section; nothing while the log is empty."""
    checks = recent(log)
    if not checks:
        return []
    lines = [
        "",
        f"## Changes recorded since {cellar.long_date(checks[-1][0])}",
        "",
        "What `python scripts/level2.py update` found different in CELLAR's metadata, under the date of that update; "
        "the weekly check can have reported it earlier. An entry can also be a correction of CELLAR's record, so it "
        "does not by itself mean that the act was amended. The full log is "
        "[`data/level2-changes.csv`](../data/level2-changes.csv).",
    ]
    for date, entries in checks:
        lines += ["", f"### Check of {cellar.long_date(date)}"]
        for heading, bullets in by_kind(logged_changes(entries, rows)):
            lines += ["", f"{heading}:", "", *bullets]
    return lines


def element(parent, tag, text=None, **attributes):
    child = ET.SubElement(parent, f"{{{ATOM}}}{tag}", attributes)
    child.text = text
    return child


def render_feed(rows, checked, log):
    """docs/changes.atom: one entry per change the tracker page lists, newest check first.

    Everything comes from the files, never from the clock: an entry is dated by its log row and the
    feed by the tracker's check date. An entry's ID is made of its log row's date, regime, CELEX
    number and kind. A second row with all four the same, from another update that day, gets /2:
    the log only grows, so the numbering holds.
    """
    ET.register_namespace("", ATOM)
    feed = ET.Element(f"{{{ATOM}}}feed")
    element(feed, "id", FEED_ID)
    element(feed, "title", "Awesome EU Fintech Regulation: Level 2 changes")
    element(feed, "subtitle", "What each update of the Level 2 tracker found different in CELLAR's metadata. An entry "
                              "can be a correction of CELLAR's record, so it does not by itself mean that the act was "
                              "amended. Not legal advice.")
    element(feed, "updated", f"{checked}T00:00:00Z")
    element(feed, "link", rel="self", type="application/atom+xml", href=FEED_URL)
    element(feed, "link", rel="alternate", type="text/html", href=f"{REPO_URL}/blob/main/docs/level2.md")
    element(element(feed, "author"), "name", "Awesome EU Fintech Regulation")
    seen = Counter()
    for date, entries in recent(log):
        for change in logged_changes(entries, rows):
            entry_id = f"{FEED_ID}/{date}/{anchor(change.regime)}/{change.celex}/{change.kind}"
            seen[entry_id] += 1
            entry = element(feed, "entry")
            element(entry, "id", entry_id if seen[entry_id] == 1 else f"{entry_id}/{seen[entry_id]}")
            element(entry, "title", f"{change.regime}: {change.act}: {FEED_KINDS[change.kind]}")
            element(entry, "updated", f"{date}T00:00:00Z")
            element(entry, "link", rel="alternate", type="text/html", href=change.url)
            element(entry, "summary", f"{change.celex}: {change.detail}", type="text")
    ET.indent(feed)
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(feed, encoding="unicode") + "\n"


def render_docs(rows, checked, log=()):
    lines = [
        "# Level 2 tracker",
        "",
        "Delegated and implementing acts the Commission has adopted under the five Level 1 acts this list "
        "covers, as recorded by [CELLAR](https://op.europa.eu/en/web/cellar), the EU Publications Office's "
        "metadata service. An act is listed under a Level 1 act when CELLAR records it as based on that act.",
        "",
        "Generated by [`scripts/level2.py`](../scripts/level2.py) from [`data/level2.csv`](../data/level2.csv) and "
        "the change log [`data/level2-changes.csv`](../data/level2-changes.csv); edit `data/level2.csv`, not this "
        "page. Nothing here is legal advice: the Official Journal texts on EUR-Lex prevail.",
        "",
        f"Checked against CELLAR on {cellar.long_date(checked)}.",
        "",
        f"To follow the changes, subscribe to the [Atom feed]({FEED_URL}).",
        "",
        "| Level 1 act | In force | No longer in force |",
        "|---|--:|--:|",
    ]
    for regime in REGIMES:
        acts = [row for row in rows if row["regime"] == regime.name]
        current = sum(row["in_force"] == "true" for row in acts)
        lines.append(f"| [{regime.name}](#{anchor(regime.name)}), {regime.citation} | {current} | {len(acts) - current} |")
    lines += [
        "",
        "*Adopted* is the date of the act and *in force from* its date of entry into force. *Applies from* lists "
        "the later dates of application CELLAR records, marked *in part* where only some provisions apply from "
        "that date; a dash means CELLAR records no separate date. Not included: drafts, ESA final reports, "
        "guidelines and Q&As (Level 3), and Official Journal corrigenda.",
    ]
    if annotated(rows):
        lines += ["", "*Level 1 article* and *What it fixes*, where a table has them, are hand-written notes, "
                      "not CELLAR data."]
    for regime in REGIMES:
        acts = [row for row in rows if row["regime"] == regime.name]
        current = [row for row in acts if row["in_force"] == "true"]
        former = [row for row in acts if row["in_force"] != "true"]
        level1 = f"https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{regime.celex}"
        intro = f"Level 1 act: [{regime.citation}]({level1}). In force: {len(current)}."
        lines += ["", f"## {regime.name}", "", " ".join([intro, NOTES.get(regime.name, "")]).strip()]
        if current:
            lines += ["", *table(current, "Applies from", applies)]
        if former:
            lines += ["", "No longer in force:", "", *table(former, "End of validity", ended)]
    lines += render_changes(log, rows)
    return "\n".join(lines) + "\n"


def render_status(rows, pending, checked):
    counts = [f"[{regime.name} {sum(row['regime'] == regime.name and row['in_force'] == 'true' for row in rows)}]"
              f"(docs/level2.md#{anchor(regime.name)})" for regime in REGIMES]
    if pending:
        waiting = f"{pending} {'measure' if pending == 1 else 'measures'} submitted but not yet adopted, " \
                  "listed under Level 2 measures"
    else:
        waiting = "none listed"
    return (f"**Status at a glance**, checked against official EU metadata (CELLAR) on {cellar.long_date(checked)}: "
            f"Level 2 acts in force under {', '.join(counts[:-1])} and {counts[-1]}. Pending: {waiting}.")


def level2_section(readme):
    lines = readme.splitlines()
    start = lines.index("## Level 2 measures")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return lines[start + 1:end]


def pending_count(readme):
    return sum(1 for line in level2_section(readme) if line.startswith("- [") and PENDING.search(line))


def replace_status(readme, status):
    block = re.compile(re.escape(STATUS_START) + r".*?" + re.escape(STATUS_END), re.S)
    if not block.search(readme):
        raise SystemExit(f"README.md has no {STATUS_START} ... {STATUS_END} block")
    return block.sub(lambda _: f"{STATUS_START}\n{status}\n{STATUS_END}", readme, count=1)


def checked_date(docs):
    match = CHECKED.search(docs)
    return cellar.iso_date(match["date"]) if match else None


def pages(rows, checked, readme, log):
    """docs/level2.md and README.md as they should read for these rows and this change log."""
    status = render_status(rows, pending_count(readme), checked)
    return render_docs(rows, checked, log), replace_status(readme, status)


def fetch():
    return parse(cellar.select(query()))


def optional_path(text):
    """An empty argument, such as an unset "$GITHUB_STEP_SUMMARY", counts as none; Path("") is the current folder."""
    return Path(text) if text else None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Level 2 tracker built from CELLAR metadata.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("update", help="query CELLAR, rewrite data/level2.csv, add what changed to "
                                       "data/level2-changes.csv and re-render both pages and the feed")
    commands.add_parser("render", help="re-render docs/level2.md, docs/changes.atom and the README status line from "
                                       "the CSV files")
    commands.add_parser("check", help="exit 1 if docs/level2.md, docs/changes.atom or the README status line is out "
                                      "of date, or the change log is malformed")
    diff = commands.add_parser("diff", help="compare CELLAR with data/level2.csv")
    diff.add_argument("--report", type=Path, help="write the issue body here if they differ, else delete it")
    diff.add_argument("--summary", type=optional_path,
                      help="add a receipt of the check here, whether or not they differ; an empty path writes none")
    args = parser.parse_args(argv)
    today = datetime.date.today().isoformat()

    if args.command == "diff":
        return watch(args, today)
    readme = README_PATH.read_text(encoding="utf-8")
    log = read_log(LOG_PATH)

    if args.command == "update":
        if log and log[-1]["checked"] > today:
            raise SystemExit(f"{LOG_PATH.name} already has an entry of {log[-1]['checked']}, after today ({today}).")
        existing, extra = read_csv(CSV_PATH) if CSV_PATH.exists() else ([], [])
        fetched = fetch()
        guard(fetched, existing)
        rows = merge(fetched, existing, extra)
        changes = compare(existing, rows)
        # Without a CSV to compare against, the acts CELLAR returns are the starting point, not changes.
        added = unrecorded(changes, log, today) if existing else []
        for entry in added:  # a row read_log() refuses would stop every later command
            if problem := row_problem(entry, len(entry), log):
                raise SystemExit(f"Nothing updated: cannot log {entry['regime']} {entry['act']}: {problem}")
        docs, readme = pages(rows, today, readme, log + added)
        feed = render_feed(rows, today, log + added)
        for change in changes:
            print(f"{change.kind}: {change.regime} {change.act}: {change.detail}")
        CSV_PATH.parent.mkdir(exist_ok=True)
        append_log(added, LOG_PATH)  # before the CSV: a run that stops in between is repeated, not lost
        CSV_PATH.write_text(to_csv(rows, extra), encoding="utf-8")
        DOCS_PATH.write_text(docs, encoding="utf-8")
        FEED_PATH.write_text(feed, encoding="utf-8")
        README_PATH.write_text(readme, encoding="utf-8")
        for regime in REGIMES:
            print(f"{regime.name}: {sum(row['regime'] == regime.name for row in rows)} acts")
        print(f"{len(added)} row(s) added to data/level2-changes.csv")
        return 0

    rows, _ = read_csv(CSV_PATH)
    checked = (checked_date(DOCS_PATH.read_text(encoding="utf-8")) if DOCS_PATH.exists() else None) or today
    docs, expected = pages(rows, checked, readme, log)
    feed = render_feed(rows, checked, log)

    if args.command == "render":
        DOCS_PATH.write_text(docs, encoding="utf-8")
        FEED_PATH.write_text(feed, encoding="utf-8")
        README_PATH.write_text(expected, encoding="utf-8")
        return 0

    stale = [path.name for path, text in ((DOCS_PATH, docs), (FEED_PATH, feed), (README_PATH, expected))
             if not path.exists() or path.read_text(encoding="utf-8") != text]
    if stale:
        print(f"Out of date: {', '.join(stale)}. Run: python scripts/level2.py render", file=sys.stderr)
        return 1
    return 0


def watch(args, today):
    """The `diff` command. It compares CELLAR with the CSV, so a malformed change log only draws a warning."""
    log_problem = ""
    try:
        read_log(LOG_PATH)
    except SystemExit as problem:
        log_problem = str(problem)
        print(f"Warning: {log_problem}", file=sys.stderr)
    rows, _ = read_csv(CSV_PATH)
    fetched = fetch()
    try:
        guard(fetched, rows)
    except SystemExit as refusal:
        if args.summary:
            add_to_summary(args.summary, receipt(fetched, f"none. {refusal}", today, log_problem))
        raise
    changes = compare(rows, fetched)
    for change in changes:
        print(f"{change.kind}: {change.regime} {change.act}: {change.detail}")
    print(f"{len(changes)} difference(s) between CELLAR and data/level2.csv")
    if args.report:
        if changes:
            args.report.write_text(report(changes, today), encoding="utf-8")
        else:
            args.report.unlink(missing_ok=True)
    if args.summary:
        found = f"{len(changes)} {'difference' if len(changes) == 1 else 'differences'} between CELLAR and"
        result = f"{found if changes else 'CELLAR matches'} `data/level2.csv`."
        add_to_summary(args.summary, receipt(fetched, result, today, log_problem))
    return 0


if __name__ == "__main__":
    sys.exit(main())
