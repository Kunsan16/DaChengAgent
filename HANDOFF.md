# DaChengAgent 换机交接

> 2026-12-12 更新。本文保留早期 Dot 隧道实验的交接记录，远端状态与阶段编号均为当时情况。当前开发请看[分阶段计划](ROADMAP.md)和[本地采集说明](README.md)，无需接通隧道。

## 项目目标

做一个个人信息筛选 Agent。每天最多推送 5 条有增量的信息，目标阅读时间为 10～15 分钟。Dot 负责联网研究，本地 Agent 负责生成研究任务、筛选候选、保存点赞和点踩，以及把文字反馈整理成可查看、可修改的兴趣画像。固定订阅加少量主动搜索是后续简报的输入，抖音先用手动分享。Agent 底座尚未选定。

## 当前进度

阶段 0 只验证 Dot 与本地应用之间的任务交接。代码基线是 `3e56392`（新增 Dot 研究任务 MCP 验证服务）。本地协议测试已通过，覆盖工具发现、取任务、SQLite 写回、相同请求重试去重和重启后读取。原电脑曾运行官方 Windows `tunnel-client`，确认了客户端可启动。

**账号侧仍待实测。** Secure MCP Tunnel 尚未接通。Dot 手动取任务和写回、定时写回是否需要确认也都没有结论。首版仍使用固定样例任务 `dot-smoke-1`。

| 文件 | 用途 |
|---|---|
| `server.py` | Python 标准库 MCP 服务，以 stdio 接收 JSON-RPC。提供 `get_research_job` 和 `submit_research_result`。 |
| `test_mcp.py` | 用临时 SQLite 数据库验证本地协议与持久化，可重复运行。 |
| `smoke.sqlite3` | 真实联调时生成的本地数据库。Git 会忽略它。 |

## 换机拉取与本地检查

交接时检查到 GitHub 远端还没有分支。**第一次换机前，需从原电脑把本地 `main` 推到 GitHub**。在原仓库目录执行：

```powershell
git push -u origin main
```

确认推送成功后，在新电脑执行：

```powershell
git clone https://github.com/Kunsan16/DaChengAgent.git
Set-Location DaChengAgent
git log -2 --oneline
python test_mcp.py
```

已经有工作副本时可在仓库目录执行 `git pull --ff-only origin main`。预期测试输出为 `PASS: MCP discovery, read, write, idempotency and persistence`。需要 Git 和 Python 3.10 或以上，无需安装 Python 依赖。

## 接上 Secure MCP Tunnel

1. 在 Platform 创建或选用一个隧道，复制 `tunnel_id`，确认它关联到 Dot 所在的 ChatGPT 工作区。创建隧道需要 Tunnels Read + Manage。 [隧道设置](https://platform.openai.com/settings/organization/tunnels)
2. 为本机客户端创建受限运行密钥，权限为 Tunnels Read + Use。密钥和客户端 profile 在新电脑本地配置。 [运行密钥](https://platform.openai.com/settings/organization/api-keys) · [权限说明](https://github.com/openai/tunnel-client/blob/master/docs/permissions.md)
3. 从官方发布页下载符合新电脑系统和架构的完整 `tunnel-client` 并解压。下面以 Windows PowerShell 为例。 [客户端下载](https://github.com/openai/tunnel-client/releases/latest)

在新电脑的仓库根目录下运行，把第一行的路径换成实际解压位置：

```powershell
$client = 'C:\Tools\tunnel-client\tunnel-client.exe'
$tunnelId = Read-Host 'tunnel_id'
$secret = Read-Host '隧道运行密钥' -AsSecureString
$env:CONTROL_PLANE_API_KEY = [System.Net.NetworkCredential]::new('', $secret).Password
Remove-Variable secret
$python = (Get-Command python.exe).Source.Replace('\', '/')
$server = (Resolve-Path -LiteralPath .\server.py).Path.Replace('\', '/')
$mcpCommand = '"{0}" "{1}"' -f $python, $server

& $client init --sample sample_mcp_stdio_local --profile dacheng-dot `
  --tunnel-id $tunnelId --mcp-command $mcpCommand
& $client doctor --profile dacheng-dot --explain
```

`doctor` 通过后，在同一个窗口执行 `& $client run --profile dacheng-dot` 并保持运行。已有 profile 可跳过 `init`。换 PowerShell 进程后，需要重新输入运行密钥。然后在 ChatGPT 插件页面选择 **Add custom MCP server → Connection → Tunnel**，创建私有插件并确认能发现两个工具。 [官方隧道指南](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) · [ChatGPT 插件](https://chatgpt.com/plugins)

## 阶段 0 验收

1. **手动调用。** 让 Dot 调用 `get_research_job`，找一条一手资料，再用返回的 `job_id` 调用 `submit_research_result`。提交成功以 `accepted: true` 回执和本机 SQLite 记录为准。若弹出写入确认，只批准当前调用。
2. **定时写回。** 停止 `tunnel-client`，将手动测试生成的 `smoke.sqlite3` 重命名留档，再启动同一 profile。让 Dot 保存一条几分钟后的单次任务，重复步骤 1。保持客户端和电脑在线。到点后先查看 Activity，不点写入批准。 [Dot 定时任务](https://learn.chatgpt.com/docs/dots/tasks-and-memory)

| 到点后观察 | 结论 |
|---|---|
| 无人批准，Dot 收到回执，且新库里有 `dot-smoke-1` | 这次定时写回无需人工确认。 |
| 取任务成功，提交结果的工具明确在等待批准 | 这次定时写回需要人工确认。 |
| 无回执也无待批准提示 | 结论未定。检查任务是否触发、隧道是否在线、工具是否被调用。 |

可在仓库根目录用只读方式核对 SQLite，数据库尚未生成时会返回错误：

```powershell
@'
import sqlite3
with sqlite3.connect("file:smoke.sqlite3?mode=ro", uri=True) as db:
    print(db.execute("SELECT job_id FROM results").fetchall())
'@ | python -
```

## 后续顺序

阶段 0 查清权限后，再做每日简报和画像反馈闭环。如果定时写回需要逐次确认，可以先让 Dot 输出同结构的候选 JSON，再由本地导入。优先验证一句文字反馈是否会改变下一次研究任务和简报排序，再决定要不要加 MCP Events、长期追踪或 Android 分享入口。
