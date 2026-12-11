# Dot MCP smoke test

Run `python test_mcp.py` to verify the local MCP exchange. Python 3.10+ works without extra packages.

Configure Secure MCP Tunnel in stdio mode with the absolute Python executable and
`D:\DaChengAgent\server.py` as its command. The server uses newline-delimited JSON-RPC over stdio and stores results in `smoke.sqlite3`.
Use `--db` with a separate file for each test phase if repeating the same sample job.

After connecting the private plugin, ask Dot to call `get_research_job`, research the question,
then call `submit_research_result` and report the receipt. For the scheduled test,
use a fresh database and check for a saved receipt without approving a write.
A prompt for approval means the scheduled write paused. An absent receipt alone
does not establish that the write required approval.

[Secure MCP Tunnel setup](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
