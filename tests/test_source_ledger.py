import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))

from make_sources import SURVEY_2025, write_pdf  # noqa: E402
from source_ledger import add, check, locate, main, normalize, pages, table  # noqa: E402

EXAMPLE = ROOT / "examples" / "cycling"


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        shutil.copytree(EXAMPLE, self.dir / "cycling")
        self.ledger = self.dir / "cycling" / "evidence.json"

    def statuses(self, result):
        return {item["id"]: item["status"] for item in result["results"]}

    def test_unchanged_sources_only_flag_the_unbacked_marker(self):
        result = check(self.ledger)
        self.assertEqual(result["status"], "review")
        self.assertEqual([item["id"] for item in result["review"]], ["lighting"])
        self.assertEqual(result["review"][0]["lines"], [9])

    def test_revised_source_lists_claims_to_review(self):
        shutil.copy(self.dir / "cycling" / "updates" / "cycling-survey.pdf",
                    self.dir / "cycling" / "sources" / "cycling-survey.pdf")
        result = check(self.ledger)
        statuses = self.statuses(result)
        self.assertEqual(statuses["trips-growth"], "altered")
        self.assertEqual(statuses["short-commutes"], "source_changed_quote_intact")
        self.assertEqual(statuses["lanes-collisions"], "moved")
        self.assertEqual(statuses["night-collisions"], "missing")
        altered = next(item for item in result["results"] if item["id"] == "trips-growth")
        self.assertIn("21 percent", altered["closest"])

    def test_update_accepts_intact_and_moved_quotes_only(self):
        shutil.copy(self.dir / "cycling" / "updates" / "cycling-survey.pdf",
                    self.dir / "cycling" / "sources" / "cycling-survey.pdf")
        self.assertTrue(check(self.ledger, update=True)["updated"])
        statuses = self.statuses(check(self.ledger))
        self.assertEqual(statuses["short-commutes"], "ok")
        self.assertEqual(statuses["lanes-collisions"], "ok")
        self.assertEqual(statuses["trips-growth"], "altered")
        claims = json.loads(self.ledger.read_text(encoding="utf-8"))["claims"]
        self.assertEqual(next(c for c in claims if c["id"] == "lanes-collisions")["page"], 3)

    def test_add_refuses_quotes_that_are_not_in_the_source(self):
        result = add(self.ledger, "x", "sources/cycling-survey.pdf", "trips grew by 81 percent")
        self.assertEqual(result["status"], "not_found")
        self.assertIn("Closest passage on page 1", result["message"])
        result = add(self.ledger, "x", "sources/cycling-survey.pdf", "Most new trips were commutes", page=2)
        self.assertIn("page(s) [1]", result["message"])

    def test_orphan_claims_and_missing_sources(self):
        report = self.dir / "cycling" / "report.md"
        report.write_text(report.read_text(encoding="utf-8").replace("[ev:short-commutes]", ""), encoding="utf-8")
        (self.dir / "cycling" / "sources" / "cycling-survey.pdf").unlink()
        statuses = check(self.ledger)["results"]
        self.assertIn({"id": "short-commutes", "report": "report.md", "status": "orphan_claim"}, statuses)
        self.assertTrue(all(item["status"] != "ok" for item in statuses))

    def test_text_sources_and_line_break_hyphens(self):
        source = self.dir / "notes.txt"
        source.write_text("Page one.\fThe docu-\nment says “hello” — twice.", encoding="utf-8")
        self.assertEqual(locate('The document says "hello" - twice.', pages(source))["pages"], [2])
        self.assertEqual(normalize("ﬁnal  Wörds"), "final wörds")

    def test_cli_exit_codes_and_table(self):
        out = self.dir / "fresh.json"
        write_pdf(self.dir / "s.pdf", SURVEY_2025)
        argv = ["add", str(out), "--id", "a", "--source", "s.pdf", "--quote", "Night-time collisions did not change"]
        with open(self.dir / "stdout", "w") as sink:
            stdout, sys.stdout = sys.stdout, sink
            try:
                self.assertEqual(main(argv), 0)
                self.assertEqual(main(argv), 2)
                self.assertEqual(main(["check", str(out)]), 0)
                self.assertEqual(main(["check", str(self.dir / "missing.json")]), 2)
            finally:
                sys.stdout = stdout
        self.assertIn("| a |  | s.pdf | 2 |", table(out))


if __name__ == "__main__":
    unittest.main()
