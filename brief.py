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


def markdown(value):
    line = " ".join(value.split())
    return re.sub(r"([\\*_\[\]\x60])", r"\\\1", html.escape(line))


def render_preview(db_path: Path, picks: list[dict]) -> str:
    if not isinstance(picks, list) or len(picks) > 5:
        raise ValueError("简报应为 0 到 5 条的列表")
    rows = {r["id"]: (r, body) for r, body in articles(db_path)}
    sections = ["# DaChengAgent · 今日简报"]
    if not picks:
        sections.append("今天没有新进展。")
    used, events = set(), set()
    for i, pick in enumerate(picks, 1):
        fields = ("version", "event", "quote", "change", "why")
        if (not isinstance(pick, dict) or type(pick.get("id")) is not int
                or pick["id"] not in rows or any(not isinstance(pick.get(k), str)
                                                 or not pick[k].strip() for k in fields)):
            raise ValueError(f"第 {i} 条字段或编号无效")
        article, body = rows[pick["id"]]
        event = pick["event"].strip().casefold()
        if article["id"] in used or event in events:
            raise ValueError(f"第 {i} 条重复")
        used.add(article["id"])
        events.add(event)
        if (article["version"] != pick["version"] or article["body_source"] == "metadata"
                or pick["quote"] not in body):
            raise ValueError(f"第 {i} 条正文已变化或引文无法核对")
        url = article["url"]
        parsed = urlsplit(url)
        if (parsed.scheme not in ("https", "http") or not parsed.hostname
                or any(ch.isspace() or ch in '<>\\' for ch in url)):
            raise ValueError(f"第 {i} 条链接无效")
        kind = "正文" if article["body_source"] == "page" else "仅有订阅摘要"
        title = pick.get("title_zh") or article["title"]
        if not isinstance(title, str):
            raise ValueError(f"第 {i} 条标题无效")
        sections.append(
            f"## {i}. {markdown(title)}\n\n"
            f"{markdown(pick['change'])}\n\n"
            f"**推荐理由**　{markdown(pick['why'])}\n\n"
            f"> {markdown(pick['quote'])}\n\n"
            f"[{markdown(article['source'])} · 原文](<{url}>) · {kind}"
        )
    return "\n\n".join(sections) + "\n"


def save(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w",
                                     encoding="utf-8") as tmp:
        tmp.write(text)
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["export", "preview"])
    parser.add_argument("--db", type=Path, default=Path("articles.sqlite3"))
    parser.add_argument("--picks", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.out.resolve() in {p.resolve() for p in (args.db, args.picks) if p}:
            raise ValueError("不能覆盖输入文件")
        if args.mode == "export":
            text = json.dumps(load_candidates(args.db), ensure_ascii=False, indent=2)
        else:
            if not args.picks:
                parser.error("preview 需要 --picks")
            text = render_preview(args.db, json.loads(args.picks.read_text(encoding="utf-8-sig")))
        save(args.out, text)
    except (ValueError, sqlite3.Error, OSError) as error:
        print(f"未更新输出，保留原文件。{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
