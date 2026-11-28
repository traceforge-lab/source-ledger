# SourceLedger

When a report is updated it is easy to shift a citation, lose the original page, or keep a conclusion that the source now supports only in part. SourceLedger keeps, for every claim, the source file, the page, the exact excerpt, and a hash of the source. When a source changes it tells you which claims still hold word for word, which excerpts moved to another page, which were reworded (with the closest new passage), and which disappeared.

It reads PDFs with selectable text (through pypdf) and plain-text or Markdown sources. Everything stays local.

## Install

Use Python 3.10 or newer.

```sh
git clone https://github.com/traceforge-lab/source-ledger.git
cd source-ledger
python -m pip install .
```

In Claude Code:

```text
/plugin marketplace add traceforge-lab/source-ledger
/plugin install source-ledger@traceforge-source-ledger
/reload-plugins
```

- `/source-ledger:cite report.md sources/` finds the excerpt behind each claim, records it, and marks the claim in the report.
- `/source-ledger:check` lists the claims to review and explains what changed.

## Example

`examples/cycling` has a short report, its ledger, and a 2025 survey. `examples/cycling/updates` holds the revised 2026 edition of the same PDF.

```sh
cd examples/cycling
source-ledger check evidence.json                     # one marker without evidence: [ev:lighting]
cp updates/cycling-survey.pdf sources/cycling-survey.pdf
source-ledger check evidence.json
```

```text
trips-growth       altered   0.973  "... grew by 21 percent between 2022 and 2025."  (was 18 percent, 2024)
lanes-collisions   moved     page 2 → 3
night-collisions   missing   "Night-time collisions did not change significantly."
short-commutes     source_changed_quote_intact
lighting           unbacked_marker  report.md line 9
```

Run `git checkout examples/cycling` to reset the example.

## Commands

```sh
source-ledger add LEDGER --id ID --source PATH --quote TEXT [--claim TEXT] [--report PATH] [--page N] [--replace]
source-ledger check LEDGER [--report PATH]... [--update]
source-ledger table LEDGER
```

`add` refuses an excerpt that is not in the source and suggests the closest passage. Matching ignores case, line breaks, hyphenation, ligatures, and curly versus straight quotes and dashes. `--page` confirms the page the excerpt should be on.

`check` compares source hashes first, so unchanged sources cost nothing. For changed sources it searches the excerpt again: `source_changed_quote_intact`, `moved`, `altered` (similarity of 0.8 or more, with the closest passage), or `missing`. It also scans each report for markers, reporting `unbacked_marker` (a marker without a ledger entry) and `orphan_claim` (a ledger entry whose marker is gone). `--update` records new hashes and pages for intact and moved excerpts only.

`table` prints the evidence table in Markdown.

Markers are `[ev:ID]` or `<!-- ev:ID -->`. Paths in the ledger are relative to the ledger file.

`add` and `check` return 0 when everything holds, 1 when there is something to review, and 2 when a file cannot be read.

## Ledger

```json
{
  "version": 1,
  "claims": [
    {
      "id": "lanes-collisions",
      "claim": "Collisions fell 7% after protected lanes",
      "report": "report.md",
      "source": "sources/cycling-survey.pdf",
      "page": 2,
      "quote": "Reported collisions involving cyclists fell by 7 percent after the protected lanes opened on the riverside avenue.",
      "source_sha256": "…",
      "checked": "2026-11-28"
    }
  ]
}
```

Scanned PDFs without a text layer cannot be matched; run OCR first.

## Contribute

Run `python -m unittest discover -s tests -v`. `python examples/make_sources.py` rebuilds the example PDFs. Use `claude plugin validate .` to check the marketplace metadata.

MIT licensed.
