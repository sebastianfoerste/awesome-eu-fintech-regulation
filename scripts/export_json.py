"""Machine-readable export of the list and the Level 2 tracker: data/export.json.

Everything in the export is copied from files in this repository: the sections and entries of
README.md, the acts in data/level2.csv, the change log data/level2-changes.csv, the date on
which docs/level2.md says the tracker was checked against CELLAR, and the repository address
and licence in CITATION.cff. The script adds no date of its own, so the same files always give
the same export, and it interprets nothing. It needs no network.

    python scripts/export_json.py            rewrite data/export.json
    python scripts/export_json.py --check    exit 1 if data/export.json no longer matches those files

Run it after every change to README.md and after `python scripts/level2.py update` or `render`.
"""

import argparse
import json
import re
import sys

import cellar
import level2
import verify_celex

EXPORT_PATH = level2.ROOT / "data" / "export.json"
CITATION_PATH = level2.ROOT / "CITATION.cff"
SCHEMA_VERSION = 1
SOURCES = ["README.md", "data/level2.csv", "data/level2-changes.csv", "docs/level2.md", "CITATION.cff"]
# The sentence docs/level2.md carries; a test checks that the page still says it.
NOTICE = "Nothing here is legal advice: the Official Journal texts on EUR-Lex prevail."

CONTENTS = "## Contents"
HEADING = re.compile(r"^(?P<level>#{2,3}) (?P<title>\S.*)$")
ANCHOR = re.compile(r"^- \[[^\]]+\]\(#[^)]+\)$")
ENTRY = re.compile(r"^- \[(?P<name>[^\]]+)\]\((?P<url>https?://[^\s)]+)\) - (?P<description>\S.*)$")
INLINE_LINK = re.compile(r"\[(?P<text>[^\]]+)\]\((?P<url>https?://[^\s)]+)\)")
BADGE = re.compile(r"\s*\[!\[.*$")
EUR_LEX = re.compile(r"^https?://eur-lex\.europa\.eu/")

# The fixed wording of the Level 2 status lines, as set out in CONTRIBUTING.md.
DATE = r"\d{1,2} [A-Z][a-z]+ \d{4}"
ADOPTED = re.compile(rf"Adopted (?P<adopted>{DATE}), in force (?P<entry_into_force>{DATE})"
                     rf"(?:, applies from (?P<applies_from>{DATE}))?\.$")
SUBMITTED = re.compile(rf"Submitted (?P<submitted>{DATE})(?:; [^;]+)*; not yet adopted\.$")


def celex_of(url):
    """The CELEX number a EUR-Lex address names, read as scripts/verify_celex.py reads it; None for any other address."""
    if not EUR_LEX.match(url):
        return None
    if by_celex := verify_celex.CELEX_URL.search(url):
        return by_celex["celex"]
    if by_eli := verify_celex.ELI_URL.search(url):
        return cellar.celex_from_eli(by_eli["path"])
    return None


def status(description):
    """The dates of a Level 2 status line, in the README's own words; None if the entry has no status line."""
    if match := ADOPTED.search(description):
        return {"state": "adopted",
                **{name: cellar.iso_date(text) if text else None for name, text in match.groupdict().items()}}
    if match := SUBMITTED.search(description):
        return {"state": "not yet adopted", "submitted": cellar.iso_date(match["submitted"])}
    return None


def entry(match):
    description = match["description"]
    return {
        "name": match["name"],
        "url": match["url"],
        "celex": celex_of(match["url"]),
        "description": description,
        "links": [{"text": link["text"], "url": link["url"], "celex": celex_of(link["url"])}
                  for link in INLINE_LINK.finditer(description)],
        "status": status(description),
    }


def read_list(readme):
    """The title, the tagline and every section of README.md that lists entries, in the README's order.

    The text is copied as it stands, Markdown included. The introduction above the Contents and
    sections without entries (Contributing) are not part of the list.
    """
    lines = readme.splitlines()
    if CONTENTS not in lines:
        raise SystemExit(f"README.md has no {CONTENTS} heading")
    title = next((BADGE.sub("", line[2:]) for line in lines if line.startswith("# ")), None)
    tagline = next((line[2:] for line in lines if line.startswith("> ")), None)
    sections, current = [], None  # current: the section or subsection that the next lines belong to
    for number, line in enumerate(lines[lines.index(CONTENTS) + 1:], start=lines.index(CONTENTS) + 2):
        if not line.strip():
            continue
        if heading := HEADING.match(line):
            current = {"title": heading["title"], "anchor": level2.anchor(heading["title"]), "note": [], "entries": []}
            if heading["level"] == "##":
                sections.append({**current, "subsections": []})
                current = sections[-1]
            elif not sections:
                raise SystemExit(f"README.md, line {number}: a subsection before the first section")
            else:
                sections[-1]["subsections"].append(current)
        elif current is None:
            if not ANCHOR.match(line):
                raise SystemExit(f"README.md, line {number}: expected a contents entry or a section heading")
        elif match := ENTRY.match(line):
            current["entries"].append(entry(match))
        elif line.startswith(("- ", "#")):
            raise SystemExit(f"README.md, line {number}: neither a heading nor an entry in the form "
                             "`- [Name](url) - Description.`")
        else:
            current["note"].append(line)
    for section in sections:
        for part in (section, *section["subsections"]):
            part["note"] = "\n\n".join(part["note"]) or None
    return {"title": title, "description": tagline,
            "sections": [section for section in sections
                         if section["entries"] or any(part["entries"] for part in section["subsections"])]}


def dates(text):
    """'2019-03-14; 2019-09-14' -> ['2019-03-14', '2019-09-14']; '' -> []."""
    return [date for date in text.split("; ") if date]


def act(row):
    return {
        "regime": row["regime"],
        "celex": row["celex"],
        "act": row["act"],
        "title": row["title"],
        "subject": level2.subject(row["title"]),
        "adopted": row["adopted"] or None,
        "entry_into_force": row["entry_into_force"] or None,
        "applies_from": dates(row["applies_from"]),
        "applies_in_part_from": dates(row["applies_in_part_from"]),
        "in_force": {"true": True, "false": False}.get(row["in_force"]),
        "end_of_validity": row["end_of_validity"] or None,
        "eli": row["eli"] or None,
        "url": level2.eurlex(row),
        # Hand-written notes, not CELLAR data; the tracker page shows the same two columns.
        "annotations": {column: " ".join(row[column].split()) for column in level2.ANNOTATIONS
                        if (row.get(column) or "").strip()},
    }


def read_tracker(rows, log, checked):
    """The tracker as docs/level2.md shows it, plus the whole change log."""
    tracked = {(row["regime"], row["celex"]): row for row in rows}
    regimes = []
    for regime in level2.REGIMES:
        acts = [row for row in rows if row["regime"] == regime.name]
        current = sum(row["in_force"] == "true" for row in acts)
        regimes.append({
            "name": regime.name,
            "celex": regime.celex,
            "citation": regime.citation,
            "url": f"https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{regime.celex}",
            "anchor": level2.anchor(regime.name),
            "note": level2.NOTES.get(regime.name),
            "in_force": current,
            "no_longer_in_force": len(acts) - current,
        })
    return {
        "checked": checked,
        "source": {"name": "CELLAR", "sparql_endpoint": cellar.ENDPOINT},
        "regimes": regimes,
        "acts": [act(row) for row in rows],
        "changes": [{**change, "url": level2.eurlex(tracked.get((change["regime"], change["celex"]), change))}
                    for change in log],
    }


def citation_field(name):
    """One top-level value of CITATION.cff; the file is flat enough to read without a YAML parser."""
    match = re.search(rf'^{re.escape(name)}: "?(?P<value>[^"\n]+?)"?$', CITATION_PATH.read_text(encoding="utf-8"), re.M)
    if not match:
        raise SystemExit(f"{CITATION_PATH.name} has no {name}")
    return match["value"]


def checked_date():
    """The date docs/level2.md gives for the last check against CELLAR. Never today's date: that would invent one."""
    checked = level2.checked_date(level2.DOCS_PATH.read_text(encoding="utf-8")) if level2.DOCS_PATH.exists() else None
    if not checked:
        raise SystemExit(f"{level2.DOCS_PATH.name} does not say when the tracker was checked against CELLAR. "
                         "Run: python scripts/level2.py render")
    return checked


def build():
    rows, _ = level2.read_csv(level2.CSV_PATH)
    return {
        "schema_version": SCHEMA_VERSION,
        "repository": citation_field("repository-code"),
        "license": citation_field("license"),
        "generated_by": "scripts/export_json.py",
        "generated_from": SOURCES,
        "notice": NOTICE,
        "list": read_list(level2.README_PATH.read_text(encoding="utf-8")),
        "level2": read_tracker(rows, level2.read_log(level2.LOG_PATH), checked_date()),
    }


def render():
    return json.dumps(build(), ensure_ascii=False, indent=2) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="JSON export of the list and the Level 2 tracker.")
    parser.add_argument("--check", action="store_true",
                        help="write nothing; exit 1 if data/export.json is missing or out of date")
    args = parser.parse_args(argv)
    text = render()
    if not args.check:
        EXPORT_PATH.write_text(text, encoding="utf-8")
        return 0
    if not EXPORT_PATH.exists() or EXPORT_PATH.read_text(encoding="utf-8") != text:
        print(f"Out of date: {EXPORT_PATH.name}. Run: python scripts/export_json.py", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
