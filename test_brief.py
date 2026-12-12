import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import brief
from collect import SCHEMA


class Sample(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "articles.sqlite3"
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(SCHEMA)
            for n in range(1, 9):
                kind = {2: "metadata", 3: "summary"}.get(n, "page")
                body = "Matrix 首页推荐\n" + "文" * 200 + "新增离线运行"
                db.execute("""INSERT INTO articles(feed_url,source,url,title,body,body_source)
                              VALUES ('rss','社群',?,?,?,?)""",
                           (f"https://example.org/{n}", f"工具 {n}", body, kind))


class ExportTests(Sample):
    def test_excerpt_and_version(self):
        rows = brief.load_candidates(self.db)
        self.assertEqual([r["id"] for r in rows], list(range(1, 9)))
        self.assertEqual(rows[0]["excerpt"], "文" * 150)
        self.assertEqual(rows[1]["excerpt"], "")
        self.assertEqual(rows[2]["body_source"], "summary")
        self.assertEqual(len(rows[0]["version"]), 64)
        self.assertNotIn("body", rows[0])

    def test_missing(self):
        missing = self.root / "missing.sqlite3"
        with self.assertRaises(sqlite3.OperationalError):
            brief.load_candidates(missing)
        self.assertFalse(missing.exists())
