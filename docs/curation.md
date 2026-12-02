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

[`level2.md`](level2.md) lists every delegated and implementing act CELLAR, the EU Publications Office's metadata service, records as based on one of the five Level 1 acts. `scripts/level2.py` keeps it in [`data/level2.csv`](../data/level2.csv) (CELEX number, citation, official title, date of the act, entry into force, dates of application, in-force flag, end of validity, ELI) and renders the tracker page and the README status line from that file:

```bash
python scripts/level2.py update   # query CELLAR, rewrite the CSV, re-render both pages
python scripts/level2.py render   # re-render after editing the CSV by hand
python scripts/level2.py check    # offline: exit 1 if a page no longer matches the CSV
python scripts/level2.py diff     # list what CELLAR now says differently from the CSV
```

Columns added to the CSV by hand survive `update`. To annotate acts, add an `article` column (the Level 1 provision an act is adopted under) or a `what_it_fixes` column (one line on what the act specifies), fill it in and run `render`. The tracker shows each of the two in every table where at least one act has it filled in, marked as hand-written notes rather than CELLAR data. The annotated entries under "Level 2 measures" in the README stay hand-written.

## Automated checks

| Check | Workflow | When | Needs network |
|---|---|---|---|
| Link check (lychee, settings in `lychee.toml`) on `README.md`, `CONTRIBUTING.md` and `docs/`; 403 and 429 are accepted because regulator sites bot-wall clients, genuine 404s fail. EUR-Lex is excluded and 202 is not accepted: EUR-Lex answers bots with an empty 202 page, so a pass there proves nothing | `.github/workflows/link-check.yml` | weekly (Mondays 06:00 UTC) and manual | yes |
| CELEX check (`scripts/verify_celex.py`): every EUR-Lex entry in the README exists in CELLAR, cites the act it links, is in force, and its "Adopted …, in force …" dates match CELLAR | `.github/workflows/link-check.yml` | weekly and manual | yes |
| Level 2 watch (`scripts/level2.py diff`): opens or updates its own issue labelled `level2-update`, leaving alone the reports people file under that label through the issue form, when CELLAR records a new act under the five Level 1 acts, an in-force flag changes, or other dates or titles change | `.github/workflows/level2-watch.yml` | weekly (Mondays 07:00 UTC) and manual | yes |
| Workflow lint ([zizmor](https://github.com/zizmorcore/zizmor) and [actionlint](https://github.com/rhysd/actionlint)) on `.github/`: zizmor looks for security problems in the workflows and the Dependabot settings, such as an action not pinned to a commit; actionlint checks the workflows' syntax, expressions and shell scripts. On pull requests a zizmor finding fails the check; the other runs send zizmor's findings to code scanning | `.github/workflows/workflow-lint.yml` | pull requests, pushes to `main`, weekly (Mondays 05:00 UTC) and manual | yes (downloads both tools) |
| [awesome-lint](https://github.com/sindresorhus/awesome-lint) on `README.md` | `.github/workflows/ci.yml` | pull requests and pushes to `main` | yes (installs awesome-lint) |
| Offline tests (`tests/`): entry format, no duplicate links, contents anchors match headings, Contents first, alphabetical sections, Level 2 status wording and dates, no placeholders, disclosure count and a disclosure on every link to the curator's repositories outside their section; the CSV is well formed and the tracker page and README status line match it; the CELLAR parsing and diffing logic on fixed answers; the link check does not accept 202 and skips EUR-Lex; the Level 2 watch rewrites only its own issue; community files present | `.github/workflows/ci.yml` | pull requests and pushes to `main` | no |

The actions these workflows use are pinned to commits. Dependabot (`.github/dependabot.yml`) proposes a new release once it is seven days old, minor and patch releases in one grouped pull request and each major release in its own, and a test fails on a floating tag.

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

The whole tracker is in `data/level2.csv`, for example `grep '^DORA,' data/level2.csv`.

## Level 1 currency

Checked on 31 October and 1 November 2026 against official sources only. Nothing here is legal advice.

- **MiCAR:** CELLAR confirms the dates of [Delegated Regulation (EU) 2025/1264](https://eur-lex.europa.eu/eli/reg_del/2025/1264/oj). The [EBA page](https://www.eba.europa.eu/regulation-and-policy/asset-referenced-and-e-money-tokens-mica) still shows the Art. 36(4) liquidity RTS at its opinion of 10 October 2025, and CELLAR records no later MiCAR delegated act.
- **DORA, MiFID II:** CELEX numbers and in-force flags confirmed by `scripts/verify_celex.py`.
- **PSD2:** the [Commission's payment services page](https://finance.ec.europa.eu/consumer-finance-and-payments/payment-services/payment-services_en) lists a political agreement on the PSD2 review of 27 November 2025; CELLAR records no PSD3 or PSR act.
- **AI Act:** amended by [Regulation (EU) 2026/1744](https://eur-lex.europa.eu/eli/reg/2026/1744/oj) of 8 July 2026 (Digital Omnibus on AI), in force 27 July 2026, per CELLAR. The README's sentence on Annex III point 5(b) and (c) has not been re-read against the amended text.

The Official Journal texts on EUR-Lex were not opened during this check (EUR-Lex answers automated clients with an empty page); re-read them before relying on this note.

## Caveats

- The annotated Level 2 entries in the README are hand-maintained. Their CELEX numbers and dates are checked against CELLAR every week, but drafts and ESA reports are not in CELLAR: check the linked primary source before relying on them.
- The tracker reports what CELLAR records. It says nothing about what an act means; the Official Journal texts on EUR-Lex prevail.
- The list covers a short set of regimes (MiCAR, DORA, MiFID II, PSD2, AI Act in financial services). Missing regimes are gaps, not exclusions.
