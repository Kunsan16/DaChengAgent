import argparse
import json
import sqlite3
import sys
from pathlib import Path

JOB = {
    "job_id": "dot-smoke-1",
    "question": "Find one primary source explaining MCP tool annotations, and summarize what readOnlyHint indicates.",
    "candidate_limit": 1,
}
STATUSES = ["completed", "no_findings"]
TOOLS = [
    {
        "name": "get_research_job",
        "description": "Read the pending smoke-test research job.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "submit_research_result",
        "description": "Save one research result locally for the supplied job. An identical retry returns the same receipt.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "job_id": {"type": "string"},
                "status": {"type": "string", "enum": STATUSES},
                "candidates": {
                    "type": "array",
                    "maxItems": 1,
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "url": {"type": "string"},
                            "finding": {"type": "string"},
                        },
                        "required": ["title", "url", "finding"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["job_id", "status", "candidates"],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
]


def result(payload, error=False):
    response = {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]}
    if error:
        response["isError"] = True
    else:
        response["structuredContent"] = payload
    return response


def submit(db, args):
    status, candidates = args.get("status"), args.get("candidates")
    if set(args) != {"job_id", "status", "candidates"} or args["job_id"] != JOB["job_id"]:
        raise ValueError("Use the job_id from get_research_job.")
    if status not in STATUSES or not isinstance(candidates, list) or len(candidates) != int(status == "completed"):
        raise ValueError("Submit one candidate with completed, or an empty list with no_findings.")
    for candidate in candidates:
        if (not isinstance(candidate, dict) or set(candidate) != {"title", "url", "finding"}
                or any(not isinstance(v, str) or not v.strip() for v in candidate.values())
                or not candidate["url"].startswith(("https://", "http://"))):
            raise ValueError("Each candidate requires a title, source URL and finding.")
    body = json.dumps(args, sort_keys=True, ensure_ascii=False)
    with db:
        db.execute("INSERT OR IGNORE INTO results VALUES (?, ?)", (JOB["job_id"], body))
        saved, = db.execute("SELECT body FROM results WHERE job_id = ?", (JOB["job_id"],)).fetchone()
        if saved != body:
            raise ValueError("This job already has a different result.")
    return {"accepted": True, "job_id": JOB["job_id"]}


def dispatch(db, method, params):
    if method == "initialize":
        version = params.get("protocolVersion")
        supported = {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"}
        return {"protocolVersion": version if version in supported else "2025-11-25",
                "capabilities": {"tools": {}}, "serverInfo": {"name": "dacheng-dot-smoke", "version": "0.1.0"}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments", {})
        try:
            if not isinstance(args, dict):
                raise ValueError("Tool arguments must be an object.")
            if name == "get_research_job":
                if args:
                    raise ValueError("get_research_job takes no arguments.")
                saved = db.execute("SELECT 1 FROM results WHERE job_id = ?", (JOB["job_id"],)).fetchone()
                return result({"job": None} if saved else JOB)
            if name == "submit_research_result":
                return result(submit(db, args))
            raise ValueError("Unknown tool.")
        except ValueError as error:
            return result({"error": str(error)}, error=True)
    raise LookupError("Method not found")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=Path(__file__).with_name("smoke.sqlite3"))
    db_path = parser.parse_args().db
    with sqlite3.connect(db_path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS results (job_id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        for line in sys.stdin.buffer:
            response = {"jsonrpc": "2.0", "id": None}
            try:
                request = json.loads(line)
                if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str):
                    raise ValueError("Invalid request")
                if "id" not in request:
                    continue
                response["id"] = request["id"]
                response["result"] = dispatch(db, request["method"], request.get("params", {}))
            except json.JSONDecodeError:
                response["error"] = {"code": -32700, "message": "Parse error"}
            except ValueError:
                response["error"] = {"code": -32600, "message": "Invalid request"}
            except LookupError:
                response["error"] = {"code": -32601, "message": "Method not found"}
            sys.stdout.buffer.write(json.dumps(response, ensure_ascii=False).encode("utf-8") + b"\n")
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
