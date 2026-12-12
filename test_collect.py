"""Exercise the collector with local feeds, real HTML extraction and a temporary DB."""

import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append(self.path)
        content = self.server.pages.get(self.path)
        if content is None:
            self.send_error(503)
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(content.encode())

    def log_message(self, *args):
        pass


class CollectorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "articles.sqlite3"
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.server.requests = []
        self.server.pages = {
            "/post?id=1": "<html><body><article><p>New offline mode lets readers "
                          "download stories and read the news on a train without a "
                          "network connection. The feature is available today for "
                          "desktop and mobile users.</p></article></body></html>",
        }
        thread = threading.Thread(target=self.server.serve_forever, args=(0.05,))
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def rss(self, *items):
        entries = "".join(
            f'<item><title>文章</title><guid isPermaLink="false">{guid}</guid>'
            f'<link>{self.base}{path}</link><description>订阅摘要</description></item>'
            for guid, path in items
        )
        return f'<rss version="2.0"><channel><title>测试</title>{entries}</channel></rss>'

    def collect(self, *paths, status=0, limit=5):
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("collect.py")),
             "--db", str(self.db), "--limit", str(limit),
             *(self.base + path for path in paths)],
            capture_output=True, timeout=20,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute("SELECT url, body, body_source FROM articles ORDER BY id").fetchall()

    def test_repeat_run_skips_known_urls_before_downloading(self):
        self.server.pages["/rss"] = self.rss(("one", "/post?id=1"))
        rows = self.collect("/rss")
        self.assertEqual(len(rows), 1)
        self.assertIn("New offline mode", rows[0][1])
        self.assertEqual(rows[0][2], "page")
        self.assertEqual(self.collect("/rss"), rows)
        self.assertEqual(self.server.requests.count("/post?id=1"), 1)

    def test_tracking_and_guid_duplicates_keep_distinct_query_ids(self):
        self.server.pages["/rss"] = self.rss(("one", "/post?id=1"), ("one", "/moved"))
        self.server.pages["/other"] = self.rss(
            ("two", "/post?id=1&amp;utm_source=other#top"), ("one", "/post?id=2")
        )
        rows = self.collect("/rss", "/other")
        self.assertEqual([row[0] for row in rows],
                         [self.base + "/post?id=1", self.base + "/post?id=2"])

    def test_feed_outage_preserves_other_feed_and_uses_summary_for_failed_page(self):
        self.server.pages["/rss"] = self.rss(("one", "/missing"), ("two", "/post?id=1"))
        rows = self.collect("/outage", "/rss", status=1, limit=1)
        self.assertEqual(rows, [(self.base + "/missing", "订阅摘要", "summary")])


if __name__ == "__main__":
    unittest.main()
