"""Tie claims to source excerpts and flag the claims to review when a source changes."""

import argparse
from datetime import date
from difflib import SequenceMatcher
import hashlib
import json
from pathlib import Path
import re
import sys
import unicodedata

MARKER = re.compile(r"<!--\s*ev:([\w.-]+)\s*-->|\[ev:([\w.-]+)\]")
FUZZY_THRESHOLD = 0.8
REVIEW = {"source_missing", "moved", "altered", "missing", "unbacked_marker", "orphan_claim"}


class LedgerError(Exception):
    """The ledger or a source could not be read."""


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


def pages(path):
    """Return the text of each page. Text files split pages on form feeds."""
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as error:
            raise LedgerError("reading PDFs needs pypdf: python -m pip install pypdf") from error
        try:
            return [page.extract_text() or "" for page in PdfReader(path).pages]
        except Exception as error:  # pypdf raises many error types for damaged files
            raise LedgerError(f"{path}: cannot read PDF ({error})") from error
    try:
        return path.read_text(encoding="utf-8-sig").split("\f")
    except (OSError, UnicodeDecodeError) as error:
        raise LedgerError(f"{path}: {error}") from error


TRANSLATE = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u00ab": '"',
                           "\u00bb": '"', "\u2013": "-", "\u2014": "-", "\u00ad": None})


def normalize(text):
    """Fold case, quotes, dashes, ligatures, hyphenated line breaks, and whitespace."""
    text = unicodedata.normalize("NFKC", text).translate(TRANSLATE)
    # Hyphens are dropped on both sides so a word split across lines still matches the quote.
    text = re.sub(r"-\s*\n\s*", "", text).replace("-", "")
    return re.sub(r"\s+", " ", text).strip().casefold()


def locate(quote, texts):
    """Find the quote: exact (normalized) match first, then the closest passage."""
    needle = normalize(quote)
    if not needle:
        raise LedgerError("quote is empty")
    normalized = [normalize(text) for text in texts]
    exact = [index + 1 for index, text in enumerate(normalized) if needle in text]
    if exact:
        return {"match": "exact", "pages": exact, "score": 1.0}
    best = {"match": "none", "pages": [], "score": 0.0}
    size = len(needle.split())

    def score(hay, start):
        window = " ".join(hay[start:start + size])
        matcher = SequenceMatcher(None, needle, window, autojunk=False)
        return (matcher.ratio() if matcher.quick_ratio() > best["score"] else 0.0), window

    for index, text in enumerate(normalized):
        hay = text.split()
        step = max(1, size // 4)
        last = max(0, len(hay) - size)
        coarse = [(score(hay, start)[0], start) for start in range(0, last + 1, step)]
        if not coarse:
            continue
        _, center = max(coarse)
        # Refine word by word around the best coarse window.
        for start in range(max(0, center - step), min(last, center + step) + 1):
            value, window = score(hay, start)
            if value > best["score"]:
                best = {"match": "fuzzy", "pages": [index + 1], "score": round(value, 3), "closest": window}
    if best["score"] < FUZZY_THRESHOLD:
        best["match"] = "none"
    return best


def load(path):
    path = Path(path)
    if not path.exists():
        return {"version": 1, "claims": []}
    try:
        ledger = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise LedgerError(f"{path}: {error}") from error
    if not isinstance(ledger.get("claims"), list):
        raise LedgerError(f"{path}: expected a 'claims' list")
    return ledger


def save(path, ledger):
    Path(path).write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def resolve(ledger_path, relative):
    return (Path(ledger_path).resolve().parent / relative).resolve()


def add(ledger_path, claim_id, source, quote, claim=None, report=None, page=None, replace=False):
    ledger = load(ledger_path)
    existing = [item for item in ledger["claims"] if item["id"] == claim_id]
    if existing and not replace:
        raise LedgerError(f"claim '{claim_id}' already exists; pass --replace to update it")
    source_path = resolve(ledger_path, source)
    if not source_path.exists():
        raise LedgerError(f"{source}: source not found")
    found = locate(quote, pages(source_path))
    if found["match"] != "exact":
        detail = f" Closest passage on page {found['pages'][0]}: \"{found['closest']}\"" if found["pages"] else ""
        return {"status": "not_found", "id": claim_id,
                "message": f"the quote does not appear in {source}.{detail}"}
    if page is not None and page not in found["pages"]:
        return {"status": "not_found", "id": claim_id,
                "message": f"the quote is on page(s) {found['pages']}, not page {page}"}
    entry = {
        "id": claim_id,
        "claim": claim or "",
        "report": report,
        "source": source,
        "page": page or found["pages"][0],
        "quote": quote,
        "source_sha256": sha256(source_path),
        "checked": date.today().isoformat(),
    }
    if report is None:
        del entry["report"]
    ledger["claims"] = [item for item in ledger["claims"] if item["id"] != claim_id] + [entry]
    save(ledger_path, ledger)
    return {"status": "added", "claim": entry, "also_on_pages": found["pages"][1:]}


def markers(report_path):
    text = Path(report_path).read_text(encoding="utf-8")
    found = {}
    for number, line in enumerate(text.splitlines(), 1):
        for match in MARKER.finditer(line):
            found.setdefault(match[1] or match[2], []).append(number)
    return found


def check(ledger_path, reports=(), update=False):
    if not Path(ledger_path).exists():
        raise LedgerError(f"{ledger_path}: ledger not found")
    ledger = load(ledger_path)
    cache = {}
    results = []
    changed = False
    for entry in ledger["claims"]:
        result = {"id": entry["id"], "source": entry["source"], "page": entry.get("page")}
        source_path = resolve(ledger_path, entry["source"])
        if not source_path.exists():
            results.append({**result, "status": "source_missing"})
            continue
        digest = sha256(source_path)
        if digest == entry.get("source_sha256"):
            results.append({**result, "status": "ok"})
            continue
        if source_path not in cache:
            cache[source_path] = pages(source_path)
        found = locate(entry["quote"], cache[source_path])
        if found["match"] == "exact" and entry.get("page") in found["pages"]:
            result["status"] = "source_changed_quote_intact"
            if update:
                entry["source_sha256"] = digest
                entry["checked"] = date.today().isoformat()
                changed = True
        elif found["match"] == "exact":
            result.update(status="moved", now_on=found["pages"])
            if update:
                entry.update(page=found["pages"][0], source_sha256=digest, checked=date.today().isoformat())
                changed = True
        elif found["match"] == "fuzzy":
            result.update(status="altered", similarity=found["score"], now_on=found["pages"],
                          closest=found["closest"], quote=entry["quote"])
        else:
            result.update(status="missing", quote=entry["quote"])
        if entry.get("claim"):
            result["claim"] = entry["claim"]
        results.append(result)

    report_paths = set(reports)
    report_paths.update(entry["report"] for entry in ledger["claims"] if entry.get("report"))
    known = {entry["id"] for entry in ledger["claims"]}
    for report in sorted(report_paths):
        path = Path(report).resolve() if report in reports else resolve(ledger_path, report)
        if not path.exists():
            results.append({"id": None, "report": report, "status": "report_missing"})
            continue
        found = markers(path)
        for claim_id, lines in sorted(found.items()):
            if claim_id not in known:
                results.append({"id": claim_id, "report": report, "lines": lines, "status": "unbacked_marker"})
        for entry in ledger["claims"]:
            if entry.get("report") and resolve(ledger_path, entry["report"]) == path and entry["id"] not in found:
                results.append({"id": entry["id"], "report": report, "status": "orphan_claim"})
    if update and changed:
        save(ledger_path, ledger)
    review = [item for item in results if item["status"] in REVIEW or item["status"] == "report_missing"]
    counts = {}
    for item in results:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return {"status": "review" if review else "ok", "counts": counts,
            "review": review, "results": results, "updated": bool(update and changed)}


def table(ledger_path):
    if not Path(ledger_path).exists():
        raise LedgerError(f"{ledger_path}: ledger not found")
    ledger = load(ledger_path)
    rows = ["| ID | Claim | Source | Page | Excerpt |", "| --- | --- | --- | --- | --- |"]
    for entry in ledger["claims"]:
        cells = [entry["id"], entry.get("claim", ""), entry["source"], str(entry.get("page", "")),
                 f"\u201c{entry['quote']}\u201d"]
        rows.append("| " + " | ".join(cell.replace("|", "\\|").replace("\n", " ") for cell in cells) + " |")
    return "\n".join(rows) + "\n"


def utf8_stdout():
    """JSON output keeps non-ASCII text; make sure a Windows console can print it."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and (stream.encoding or "").lower() != "utf-8":
            try:
                stream.reconfigure(encoding="utf-8")
            except (ValueError, OSError):
                pass


def main(argv=None):
    utf8_stdout()
    parser = argparse.ArgumentParser(prog="source-ledger", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    add_parser = commands.add_parser("add", help="record a claim and the excerpt that supports it")
    add_parser.add_argument("ledger")
    add_parser.add_argument("--id", required=True)
    add_parser.add_argument("--source", required=True, help="path relative to the ledger file")
    add_parser.add_argument("--quote", required=True)
    add_parser.add_argument("--claim")
    add_parser.add_argument("--report", help="report path relative to the ledger file")
    add_parser.add_argument("--page", type=int)
    add_parser.add_argument("--replace", action="store_true")
    check_parser = commands.add_parser("check", help="list claims whose evidence needs review")
    check_parser.add_argument("ledger")
    check_parser.add_argument("--report", action="append", default=[], help="extra report to scan for markers")
    check_parser.add_argument("--update", action="store_true",
                              help="accept new hashes and pages where the quote is still exact")
    table_parser = commands.add_parser("table", help="print the evidence table as Markdown")
    table_parser.add_argument("ledger")
    args = parser.parse_args(argv)
    try:
        if args.command == "add":
            result = add(args.ledger, args.id, args.source, args.quote, args.claim, args.report,
                         args.page, args.replace)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0 if result["status"] == "added" else 1
        if args.command == "check":
            result = check(args.ledger, args.report, args.update)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0 if result["status"] == "ok" else 1
        sys.stdout.write(table(args.ledger))
        return 0
    except LedgerError as error:
        print(json.dumps({"status": "error", "error": str(error)}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
