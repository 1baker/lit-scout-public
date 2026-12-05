import contextlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import lit_scout


OA = {"source": "MED", "id": "1", "title": "Example work", "pmcid": "PMC123456",
      "isOpenAccess": "Y"}
CLOSED = {"source": "MED", "id": "2", "title": "Another work", "pmcid": "PMC234567",
          "isOpenAccess": "N"}
XML = b"<article><front/></article>"


class SearchSaveFetchTests(unittest.TestCase):
    def test_cli_search_saves_and_upserts_then_fetches_one_article(self):
        response = json.dumps({"resultList": {"result": [OA, CLOSED]}}).encode()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            db = root / "papers.sqlite"
            xml = root / "article.xml"
            with patch("lit_scout._read", side_effect=[response, response, XML]) as read:
                with contextlib.redirect_stdout(io.StringIO()) as stdout:
                    for _ in range(2):
                        self.assertEqual(lit_scout.main(["search", "one & two", "--limit", "2",
                                                        "--save", str(db)]), 0)
                    self.assertIn("Example work", stdout.getvalue())
                self.assertEqual(lit_scout.main(["fetch", "--db", str(db), "PMC123456", str(xml)]), 0)
                self.assertEqual(parse_qs(urlsplit(read.call_args_list[0].args[0]).query)["query"],
                                 ["one & two"])
                self.assertEqual(read.call_args.args[0], "/PMC123456/fullTextXML")
                self.assertEqual(read.call_count, 3)
            with contextlib.closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM works").fetchone()[0], 2)
            self.assertEqual(xml.read_bytes(), XML)

    def test_fetch_refuses_unqualified_identifiers_and_preserves_existing_file(self):
        response = json.dumps({"resultList": {"result": [OA, CLOSED]}}).encode()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            db = root / "papers.sqlite"
            xml = root / "article.xml"
            xml.write_bytes(b"existing")
            with patch("lit_scout._read", return_value=response):
                lit_scout.save(db, lit_scout.search("example"))
            with patch("lit_scout._read") as read:
                for identifier in ("PMC234567", "PMC999999", "../PMC123456"):
                    with self.subTest(identifier=identifier), self.assertRaises(ValueError):
                        lit_scout.fetch(db, identifier, xml)
                with self.assertRaises(FileExistsError):
                    lit_scout.fetch(db, "PMC123456", xml)
                read.assert_not_called()
            self.assertEqual(xml.read_bytes(), b"existing")

    def test_missing_database_is_not_created_by_fetch(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            db = root / "absent.sqlite"
            with patch("lit_scout._read") as read, self.assertRaises(sqlite3.OperationalError):
                lit_scout.fetch(db, "PMC123456", root / "article.xml")
            read.assert_not_called()
            self.assertFalse(db.exists())
