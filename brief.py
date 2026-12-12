"""Read-only candidate export and evidence-checked Markdown previews."""
import argparse
import hashlib
import html
import json
import os
import re
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def clean(body):
    lines = (line.strip() for line in body.splitlines())
    return "\n".join(line for line in lines if line and not line.startswith((
        "Matrix 是少数派的写作社区", "文章代表作者个人观点", "AI 辅助创作声明",
        "solidot新版网站常见问题", "本文已被查看",
    )) and line not in {"Matrix 首页推荐", "消息"})


def articles(db_path):
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        for row in db.execute("""SELECT id, source, title, published_at, url, body_source, body
                                 FROM articles ORDER BY id"""):
            item = dict(row)
            body = item.pop("body")
            item["version"] = digest(body)
            item["excerpt"] = "" if row["body_source"] == "metadata" else clean(body)[:150]
            yield item, body


def load_candidates(db_path: Path) -> list[dict]:
    return [item for item, _ in articles(db_path)]
