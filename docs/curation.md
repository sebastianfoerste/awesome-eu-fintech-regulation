# How this list is curated and checked

Detail moved out of the README. Nothing here is legal advice.

## Inclusion rules

Taken from [CONTRIBUTING.md](../CONTRIBUTING.md). An entry qualifies if it is one of:

- an EU legislative text or official Level 2/3 measure;
- a regulator page or register;
- a genuinely open-source tool (OSI license, public repo, runs without a paid account);
- a free tracker or guide of lasting value.

Primary sources win over commentary. Blog posts and law-firm client alerts are out of scope. Entries can be removed when they go stale, get archived, or turn into a sales funnel.

## Self-promotion

The list's maintainer also maintains four of the linked tools. They sit in their own section, "Maintained by the curator", with a disclosure line, and meet the same maturity rule as every other tool. One of them, micar-register-observatory, is also linked from the ESMA interim MiCA register entry under "Regulators and registers", with a disclosure in that entry. A test checks that the number in the section's disclosure line matches the number of its entries and the number on this page, and that every other link in the README to the maintainer's repositories carries a disclosure.

## Level 2 tracker

[`level2.md`](level2.md) lists every delegated and implementing act CELLAR, the EU Publications Office's metadata service, records as based on one of the five Level 1 acts. `scripts/level2.py` keeps it in [`data/level2.csv`](../data/level2.csv) (CELEX number, citation, official title, date of the act, entry into force, dates of application, in-force flag, end of validity, ELI), logs what each update changed in [`data/level2-changes.csv`](../data/level2-changes.csv), and renders the tracker page, the change feed [`changes.atom`](changes.atom) and the README status line from the two files:

```bash
python scripts/level2.py update   # query CELLAR, rewrite the CSV, log the changes, re-render both pages and the feed
python scripts/level2.py render   # re-render both pages and the feed after editing data/level2.csv by hand
python scripts/level2.py check    # offline: exit 1 if a page or the feed no longer matches the CSV files
python scripts/level2.py diff     # list what CELLAR now says differently from the CSV
```

Columns added to the CSV by hand survive `update`. To annotate acts, add an `article` column (the Level 1 provision an act is adopted under) or a `what_it_fixes` column (one line on what the act specifies), fill it in and run `render`. The tracker shows each of the two in every table where at least one act has it filled in, marked as hand-written notes rather than CELLAR data. The annotated entries under "Level 2 measures" in the README stay hand-written.

### Change log

`update` compares CELLAR's answer with the CSV and adds one row to the end of `data/level2-changes.csv` for each difference. It never changes a row that is already there, and repeating an update does not log a change twice. The columns are:

| Column | Content |
|---|---|
| `checked` | date of the update that recorded the difference; the weekly check can have reported it earlier |
| `kind` | `new` (an act the tracker did not have), `in_force` (the in-force flag changed), `changed` (another field changed) or `removed` (CELLAR no longer returns the act) |
| `regime`, `celex`, `act` | the Level 1 act it is listed under, its CELEX number and its citation |
| `detail` | the dates and flag of a new act, the old and the new value of each field that changed, or `no longer returned by CELLAR` |

The section at the foot of the tracker page lists the newest rows, worded like the weekly issue. A row records a difference in the metadata. Whether the act was amended or CELLAR corrected its own record has to be read from the source.

The log was added after the tracker, whose first version was checked against CELLAR on 15 October 2026. Its two rows dated 1 November 2026 were derived from the git history of `data/level2.csv`, by comparing the file before and after the update of that day.

The Atom feed `docs/changes.atom` carries the same rows as that section, one entry per row. Its dates come from the log and the tracker's check date, and an entry keeps its ID, so a feed reader shows each change once. To subscribe, use the [raw file's address](https://raw.githubusercontent.com/sebastianfoerste/awesome-eu-fintech-regulation/main/docs/changes.atom).

Don't edit the log by hand. The scripts and the offline tests refuse a row that is malformed, repeated or out of date order. They do not compare the log with its git history, so a change to earlier rows that passes these checks has to be caught in review.

### Digest draft

`scripts/digest.py` turns the change log into the Markdown draft of a change digest: a summary table and, for each check, the logged changes in the wording of the tracker page, each with the subject of its act from the official title. The draft opens with a notice that it is not reviewed and not for publication, and ends with a checklist for the person who reviews it.

```bash
python scripts/digest.py                                     # every check in the log
python scripts/digest.py --month 2026-12                     # the checks of one month; or --since and --until with dates
python scripts/digest.py --month 2026-12 --output draft.md   # write the draft to a file instead of printing it
```

The script reads the committed files only and takes no date from the clock. No workflow runs it and it publishes nothing; what becomes of a draft is for the person who reviews it to decide.

## JSON export

[`data/export.json`](../data/export.json) holds the list and the tracker in one file, for programs that would otherwise have to parse the README. `scripts/export_json.py` copies it from `README.md`, `data/level2.csv`, `data/level2-changes.csv`, the check date on [`level2.md`](level2.md) and the repository address and licence in `CITATION.cff`. It adds no date of its own, so the same files always give the same export.

```bash
python scripts/export_json.py           # rewrite data/export.json
python scripts/export_json.py --check   # offline: exit 1 if data/export.json no longer matches those files
```

Run it after every change to `README.md` and after `python scripts/level2.py update` or `render`. A test and a CI step fail while the committed file is stale.

| Key | Content |
|---|---|
| `schema_version`, `repository`, `license`, `generated_by`, `generated_from`, `notice` | the version of this layout, the repository address and licence from `CITATION.cff`, the script and the files the export is copied from, and the tracker page's sentence that nothing here is legal advice |
| `list` | the README's `title` and `description` (its tagline) and its `sections`: each with `title`, `anchor`, `note` (the text under the heading, such as the disclosure line), `entries` and `subsections`. The introduction above the Contents and sections without entries are left out |
| each entry | `name`, `url` and `description` as written in the README, Markdown included; `links`, the links inside the description; `celex`, the CELEX number a EUR-Lex address names; `status`, the dates of a Level 2 status line (`adopted`, `entry_into_force` and `applies_from`, or `submitted`), `null` for an entry without one |
| `level2.checked` | the date the tracker page gives for the last check against CELLAR |
| `level2.regimes` | the five Level 1 acts: name, CELEX number, citation, EUR-Lex address and the two counts of the tracker page |
| `level2.acts` | one object per row of `data/level2.csv` with the row's columns, `applies_from` and `applies_in_part_from` as lists and `in_force` as `true` or `false`; plus `subject` as the tracker page shows it, `url` (the act on EUR-Lex) and `annotations` (the hand-written `article` and `what_it_fixes`, where filled in) |
| `level2.changes` | every row of the change log, with the EUR-Lex address of its act |

Dates are in the form `2026-12-24`; `null` or an empty list means that the source gives none. The export repeats what the README and CELLAR's metadata say and adds nothing, so the [caveats](#caveats) below apply to it as well.

## Dates of application

[`deadlines.md`](deadlines.md) is a calendar of the dates of application the tracker records: one row for each date CELLAR gives for an act in force, with a link to the act's Official Journal text on EUR-Lex and the row and column of `data/level2.csv` that record the date. The page is split at the tracker's check date into the dates after it and the dates on or before it. `scripts/deadlines.py` generates it from `data/level2.csv`:

```bash
python scripts/deadlines.py           # rewrite docs/deadlines.md; run it after level2.py update or render
python scripts/deadlines.py --check   # offline: exit 1 if the page no longer matches data/level2.csv
```

The page holds no date that is not in the CSV. The dates from which the Level 1 acts themselves apply are not recorded in this repository, so they are not on it.

## Automated checks

[![Level 2 watch](https://github.com/sebastianfoerste/awesome-eu-fintech-regulation/actions/workflows/level2-watch.yml/badge.svg)](https://github.com/sebastianfoerste/awesome-eu-fintech-regulation/actions/workflows/level2-watch.yml)

| Check | Workflow | When | Needs network |
|---|---|---|---|
| Link check (lychee, settings in `lychee.toml`) on `README.md`, `CONTRIBUTING.md` and `docs/`; 403 and 429 are accepted because regulator sites bot-wall clients, genuine 404s fail. EUR-Lex and the `data.europa.eu/eli` addresses that redirect to it are excluded and 202 is not accepted: EUR-Lex answers bots with an empty 202 page, so a pass there proves nothing | `.github/workflows/link-check.yml` | weekly (Mondays 06:00 UTC) and manual | yes |
| CELEX check (`scripts/verify_celex.py`): every EUR-Lex entry in the README exists in CELLAR, cites the act it links, is in force, and its "Adopted …, in force …" dates match CELLAR | `.github/workflows/link-check.yml` | weekly and manual | yes |
| Level 2 watch (`scripts/level2.py diff`): opens or updates its own issue labelled `level2-update`, leaving alone the reports people file under that label through the issue form, when CELLAR records a new act under the five Level 1 acts, an in-force flag changes, or other dates or titles change. Every run that gets an answer from CELLAR leaves a receipt | `.github/workflows/level2-watch.yml` | weekly (Mondays 07:00 UTC) and manual | yes |
| Workflow lint ([zizmor](https://github.com/zizmorcore/zizmor) and [actionlint](https://github.com/rhysd/actionlint)) on `.github/`: zizmor looks for security problems in the workflows and the Dependabot settings, such as an action not pinned to a commit; actionlint checks the workflows' syntax, expressions and shell scripts. On pull requests a zizmor finding fails the check; the other runs send zizmor's findings to code scanning | `.github/workflows/workflow-lint.yml` | pull requests, pushes to `main`, weekly (Mondays 05:00 UTC) and manual | yes (downloads both tools) |
| Generated files (`scripts/export_json.py --check` and `scripts/deadlines.py --check`): `data/export.json` and `docs/deadlines.md` still match `README.md` and the tracker files. The offline tests in the last row check the same, and that the export, the calendar and the digest draft repeat their sources, state no date the sources do not hold and take none from the clock | `.github/workflows/ci.yml` | pull requests and pushes to `main` | no |
| [awesome-lint](https://github.com/sindresorhus/awesome-lint) on `README.md` | `.github/workflows/ci.yml` | pull requests and pushes to `main` | yes (installs awesome-lint) |
| Offline tests (`tests/`): entry format, no duplicate links, contents anchors match headings, Contents first, alphabetical sections, Level 2 status wording and dates, no placeholders, disclosure count and a disclosure on every link to the curator's repositories outside their section; the CSV and the change log are well formed and the tracker page, change feed and README status line match them; the CELLAR parsing, diffing and logging logic and the weekly receipt on fixed answers; the link check does not accept 202 and skips EUR-Lex; the Level 2 watch rewrites only its own issue and writes its receipt; community files present | `.github/workflows/ci.yml` | pull requests and pushes to `main` | no |

The actions these workflows use are pinned to commits. Dependabot (`.github/dependabot.yml`) proposes a new release once it is seven days old, minor and patch releases in one grouped pull request and each major release in its own, and a test fails on a floating tag.

The receipt of the Level 2 watch is the job summary on the page of each [run](https://github.com/sebastianfoerste/awesome-eu-fintech-regulation/actions/workflows/level2-watch.yml). It gives the date, the SHA-256 of the `data/level2.csv` compared, the number of acts CELLAR returned under each Level 1 act and the result: a match, or the number of differences. To see which version of the file was compared, run `sha256sum data/level2.csv` on a checkout. A run in which CELLAR returns no acts for one of the regimes leaves a receipt without a result and fails; a run that cannot reach CELLAR fails without a receipt. The receipt covers metadata only and is not a legal check. The badge above shows whether the last run completed, also when it found differences; those are in the receipt and in the `level2-update` issue.

GitHub disables the scheduled workflows of a public repository automatically when there has been no repository activity for 60 days ([GitHub documentation](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)). The weekly checks in the table then stop until someone enables them again. To do that, open the repository's Actions tab, choose the workflow in the left sidebar and click **Enable workflow**, or run `gh workflow enable level2-watch.yml`, and do the same for `link-check.yml` and `workflow-lint.yml` ([GitHub documentation](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows#enabling-a-workflow)).

Run the offline tests locally:

```bash
pip install pytest
python -m pytest -q
```

## Query the list from the shell

The list is CC0 and needs no install. To print the annotated Level 2 entries and their status lines:

```bash
git clone https://github.com/sebastianfoerste/awesome-eu-fintech-regulation
cd awesome-eu-fintech-regulation
sed -n '/^## Level 2 measures/,/^## Legislation/p' README.md | grep -oE '^- \[[^]]*\]|(Adopted|Submitted) [^;]*(;[^;]*)*\.$' | sed 's/^- //'
```

Output on the current README:

```text
[Delegated Regulation (EU) 2025/1264]
Adopted 27 June 2025, in force 23 October 2025.
[EBA final report EBA/RTS/2024/10]
Submitted 13 June 2024; the Commission proposed amendments on 28 August 2025; not yet adopted.
[EBA asset-referenced and e-money token page]
```

The whole tracker is in `data/level2.csv`, for example `grep '^DORA,' data/level2.csv`, and its changes are in `data/level2-changes.csv`, for example `grep ',PSD2,' data/level2-changes.csv`. For a program, [`data/export.json`](../data/export.json) has the list and the tracker as JSON, for example `python -c "import json; print(json.load(open('data/export.json', encoding='utf-8'))['level2']['checked'])"`; see [JSON export](#json-export).

## Level 1 currency

Checked on 31 October and 1 November 2026, and the AI Act point on 24 December 2026, against official sources only. Nothing here is legal advice.

- **MiCAR:** CELLAR confirms the dates of [Delegated Regulation (EU) 2025/1264](https://eur-lex.europa.eu/eli/reg_del/2025/1264/oj). The [EBA page](https://www.eba.europa.eu/regulation-and-policy/asset-referenced-and-e-money-tokens-mica) still shows the Art. 36(4) liquidity RTS at its opinion of 10 October 2025, and CELLAR records no later MiCAR delegated act.
- **DORA, MiFID II:** CELEX numbers and in-force flags confirmed by `scripts/verify_celex.py`.
- **PSD2:** the [Commission's payment services page](https://finance.ec.europa.eu/consumer-finance-and-payments/payment-services/payment-services_en) lists a political agreement on the PSD2 review of 27 November 2025; CELLAR records no PSD3 or PSR act.
- **AI Act:** amended by [Regulation (EU) 2026/1744](https://eur-lex.europa.eu/eli/reg/2026/1744/oj) of 8 July 2026 (Digital Omnibus on AI), in force 27 July 2026, per CELLAR. The README's sentence on Annex III point 5(b) and (c) matches the consolidated text of 27 July 2026 (CELEX 02024R1689-20260727, read in the EUR-Lex copy kept in [eu-ai-act-classifier](https://github.com/sebastianfoerste/eu-ai-act-classifier/tree/main/sources)).

No text was opened on EUR-Lex itself during this check (EUR-Lex answers automated clients with an empty page); re-read them before relying on this note.

## Caveats

- The annotated Level 2 entries in the README are hand-maintained. Their CELEX numbers and dates are checked against CELLAR every week, but drafts and ESA reports are not in CELLAR: check the linked primary source before relying on them.
- The tracker reports what CELLAR records. It says nothing about what an act means; the Official Journal texts on EUR-Lex prevail.
- The list covers a short set of regimes (MiCAR, DORA, MiFID II, PSD2, AI Act in financial services). Missing regimes are gaps, not exclusions.
