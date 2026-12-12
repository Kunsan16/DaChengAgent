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
                body = "Matrix 首页推荐\n" + "文" * 200 + "新增离线运行功能"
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


class PreviewTests(Sample):
    def setUp(self):
        super().setUp()
        self.picks = [
            dict(id=r["id"], version=r["version"], event=str(r["id"]),
                 quote="新增离线运行", why="无需联网", change="首次收录")
            for r in brief.load_candidates(self.db)
        ]

    def test_evidence(self):
        page = brief.render_preview(self.db, self.picks[:1])
        for text in ("https://example.org/1", "新增离线运行", "无需联网", "首次收录"):
            self.assertIn(text, page)
        self.assertIn("没有新进展", brief.render_preview(self.db, []))

    def test_invalid(self):
        a, metadata, other = self.picks[:3]
        for invalid in ([dict(a, id=999)], [dict(a, version="old")],
                        [dict(a, quote="虚构")], [metadata], [a, a],
                        [dict(a, event=other["event"]), other], [dict(a, why=" ")]):
            with self.assertRaises(ValueError):
                brief.render_preview(self.db, invalid)

    def test_limit(self):
        six = self.picks[2:]
        self.assertEqual(brief.render_preview(self.db, six[:5]).count("\n## "), 5)
        self.assertRaises(ValueError, brief.render_preview, self.db, six)

    def test_cli_preserves_previous(self):
        picks = self.root / "picks.json"
        out = self.root / "preview.md"
        before = self.db.read_bytes()
        args = ["preview", "--db", str(self.db), "--out", str(out), "--picks", str(picks)]
        picks.write_text(json.dumps(self.picks[:1]), encoding="utf-8")
        self.assertEqual(brief.main(args), 0)
        first = out.read_bytes()
        self.assertEqual(brief.main(args), 0)
        self.assertEqual(out.read_bytes(), first)
        picks.write_text("bad json", encoding="utf-8")
        self.assertNotEqual(brief.main(args), 0)
        self.assertEqual(out.read_bytes(), first)
        self.assertNotEqual(brief.main(["export", "--db", str(self.db), "--out", str(self.db)]), 0)
        self.assertEqual(self.db.read_bytes(), before)
