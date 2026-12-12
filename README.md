# DaChengAgent

[分阶段计划与验收标准](ROADMAP.md) · 当前支持手动采集、离线预览和 DSH 两轮筛选。定时推送与兴趣学习尚未启用。

## 第一阶段 · 中文简报

在仓库根目录使用 PowerShell。首次运行需准备下方的本地 RSS 库、Python 虚拟环境和个人画像。安装 [DeepSeek Harness 官方 Python SDK](https://github.com/deepseek-ai/deepseek-harness/tree/master/python/sdk) 会同时安装对应的 DSH 运行程序，无需另外启动 Web 服务。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-agent.txt
.\.venv\Scripts\python.exe brief.py export --out local/candidates.json
```

在 Git 忽略的 `local/profile.json` 中填写画像。已有文件直接复用。最小示例如下。

```json
{"topics":["开源工具"],"accepted_usage_modes":["可直接使用"],"excluded_topics":[]}
```

### 在本机预览

从候选里选最多 5 条，将下面的占位内容改为真实值，保存为 `local/picks.json`。从候选复制编号和正文版本，引用须来自本机原文。相同事件使用同一标识。只提供标题的条目不能入选。没有符合条件的文章就写 `[]`。

```json
[{"id":1,"version":"候选的 version","event":"事件标识","quote":"原文连续片段","change":"首次收录或新变化","why":"推荐理由"}]
```

```powershell
.\.venv\Scripts\python.exe brief.py preview --picks local/picks.json --out local/manual.md
```

### DSH 真实筛选

先在当前进程配置有额度的 `DEEPSEEK_API_KEY`。如变量已设置，可跳过下面的输入步骤。密钥不写入画像、脚本或 Git。

```powershell
if (-not $env:DEEPSEEK_API_KEY) {
    $secret = Read-Host 'DeepSeek API Key' -AsSecureString
    $env:DEEPSEEK_API_KEY = [System.Net.NetworkCredential]::new('', $secret).Password
    Remove-Variable secret
}
```

仅在允许向 DeepSeek 发送以下信息时使用 `--live`。下例将本月预算保护设为 1 元，无此参数时预算默认 20 元。预算按本地记录估算，不能替代供应商的扣费限制。

```powershell
.\.venv\Scripts\python.exe agent.py --live --budget 1
```

1. 默认读取本机 `articles.sqlite3`，可用 `--db` 换库。按入库顺序选最近 30 条尚未标为已读且有文字的候选。初筛只传编号、标题、来源、内容类型、前 150 字及画像中的主题、使用方式和排除项。
2. 入围不超过 5 条。复核发送每条清理后前 16,000 个字符，英文内容用中文概括，证据保留原语种。用 `--seen local/read.json` 可传入另存的历史选择列表，跳过相同编号和版本，并提供最近 20 条历史标题与要点供比较。预览不会自动标记已读。
3. 校验编号、版本、连续引文、重复事件标识和条数。查看 `local/brief.md` 与 `local/selection.json`。引文匹配不能证明结论正确，仍需人工复核。命令失败时不要把旧文件当作新结果。
4. `agent.py` 不带 `--live` 只复用本地缓存。相同模型与请求命中已验证结果时免调用。DSH 使用独立的临时目录和 [受限配置](dsh.patch.yml)，不加载桌面会话。遇到 QUOTA 请检查当前 Key 的可用额度。

可选的 `local/topic_rules.json` 只在本机生效。例如 `{"开源工具":["开源项目","open source"]}`。程序按组在来源标题和复核片段中查找关键词，显示命中情况，保留至少命中一组的文章，命中组数多的排前。只在模型结果上做过滤，可能漏掉同义表达。设为 `{}` 可关闭。改完后用 `.\.venv\Scripts\python.exe agent.py` 在原始结果缓存上重排，无需付费。

用量写入 `local/usage.sqlite3` 的 `calls` 表。按北京时间自然月累计，取 [DeepSeek Flash 高峰单价](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) 保守估算，输入未命中、命中、输出分别为每百万 Token 2、0.04、8 元，按 2026-12-12 的价格计算。未知用量保留预留额，明确的额度拒绝单独记录。离线预览无模型费用。

### 验证

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
$env:DACHENG_DSH_TEST = '1'
.\.venv\Scripts\python.exe -m unittest -v test_dsh
Remove-Item Env:DACHENG_DSH_TEST
```

第二项用虚拟密钥、临时数据库和本机模拟接口验证真实 DSH 运行程序。它检查模型名、两轮请求和空工具列表，不产生云端费用。

## 本地 RSS 采集

在仓库根目录用 PowerShell 运行。首次使用需创建虚拟环境、安装依赖。本机已用 Python 3.12 验证。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

每次采集执行一次以下命令，无需 Dot、隧道或模型密钥。

```powershell
.\.venv\Scripts\python.exe collect.py
```

默认读取少数派、Solidot 和 GitHub Blog 各自返回的前 5 条。这个限制控制每次检查的范围，包含已收录的条目。高频订阅可以调大范围，避免遗漏。也可以传入一个或多个可信的公开订阅地址，覆盖本次默认列表。

```powershell
.\.venv\Scripts\python.exe collect.py --limit 20 --db sample.sqlite3 https://sspai.com/feed https://github.blog/feed/
```

feedparser 解析 RSS 或 Atom，Trafilatura 提取网页正文。数据保存在脚本旁的 `articles.sqlite3`，独立于 MCP 测试库。用以下命令只读查看最新入库的文章。

```powershell
.\.venv\Scripts\python.exe -c "import sqlite3; db = sqlite3.connect('file:articles.sqlite3?mode=ro', uri=True); [print(*row) for row in db.execute('SELECT id, source, title, body_source, url FROM articles ORDER BY id DESC LIMIT 15')]"
```

- `page`、`summary`、`metadata` 分别统计新增的网页正文、仅有订阅摘要、仅有元数据。网页可能包含站点提示或推广文字。
- `duplicate` 表示跨源网址相同，或同一源内条目 ID 相同。比对网址前去除片段和常见跟踪参数，保留文章 ID。已收录条目不会重新下载或更新，包括先前只有摘要的条目。不同网址的同题报道留给后续筛选。
- `invalid` 表示链接缺失或无效。`rows` 是库中总条数。订阅源读取失败时继续处理其他源，最后返回退出码 1。

采集命令只生成候选库。尚未启用自动定时、Agent 筛选和推送。运行 `.\.venv\Scripts\python.exe -m unittest -v test_collect` 可用本地临时订阅源和临时数据库验证采集。

## Dot MCP smoke test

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
