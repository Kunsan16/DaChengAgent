import json
import subprocess
import sys
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as temp:
    db = str(Path(temp) / "test.db")
    cmd = [sys.executable, str(Path(__file__).with_name("server.py")), "--db", db]
    calls = [
        ("initialize", {"protocolVersion": "2025-11-25"}),
        ("tools/list", {}),
        ("tools/call", {"name": "get_research_job", "arguments": {}}),
        ("tools/call", {"name": "submit_research_result", "arguments": {
            "job_id": "dot-smoke-1", "status": "no_findings", "candidates": []}}),
    ]
    calls += [calls[-1], calls[2]]
    def run(batch):
        request = "\n".join(json.dumps(dict(jsonrpc="2.0", id=i, method=m, params=p))
                            for i, (m, p) in enumerate(batch))
        proc = subprocess.run(cmd, input=request, text=True, capture_output=True, check=True)
        return [json.loads(line)["result"] for line in proc.stdout.splitlines()]
    init, listing, job, first, retry, done = run(calls)
    assert init["protocolVersion"] == "2025-11-25"
    assert {t["name"] for t in listing["tools"]} == {"get_research_job", "submit_research_result"}
    assert job["structuredContent"]["job_id"] == "dot-smoke-1"
    assert first["structuredContent"] == retry["structuredContent"] == {"accepted": True, "job_id": "dot-smoke-1"}
    assert done["structuredContent"]["job"] is None
    assert run([calls[2]])[0]["structuredContent"]["job"] is None
print("PASS: MCP discovery, read, write, idempotency and persistence")
