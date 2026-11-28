"""Rebuild the README figure from the cycling example: python docs/make_charts.py"""

from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "docs")]
from source_ledger import check  # noqa: E402
import svgchart  # noqa: E402

work = Path(tempfile.mkdtemp()) / "cycling"
shutil.copytree(ROOT / "examples/cycling", work)
shutil.copy(work / "updates/cycling-survey.pdf", work / "sources/cycling-survey.pdf")
result = check(work / "evidence.json")
counts = result["counts"]
claims = sum(v for k, v in counts.items() if k not in ("unbacked_marker", "orphan_claim", "report_missing"))

rows = [
    ("Hash check alone", claims, "warn", "all flagged, no detail"),
    ("Excerpt still on its page", counts.get("source_changed_quote_intact", 0), "good", "✓ nothing to do"),
    ("Excerpt moved page", counts.get("moved", 0), "s1", "update the page number"),
    ("Excerpt reworded", counts.get("altered", 0), "bad", "✗ re-read: 18% became 21%"),
    ("Excerpt removed", counts.get("missing", 0), "bad", "✗ claim lost its support"),
    ("Marker without evidence", counts.get("unbacked_marker", 0), "bad", "✗ claim never had a source"),
]
svgchart.hbar(
    ROOT / "docs/review.svg",
    "Claims to review after the survey PDF was replaced by its 2026 edition",
    "A file hash only says the source changed. SourceLedger re-finds each excerpt and sorts the claims.",
    rows, maximum=5, note=f"Report with {claims} cited claims and one uncited marker. Bars count claims.",
)
print("wrote docs/review.svg")
