# DaChengAgent 离线简报预览实施计划

> 供后续开发使用。执行时可用 superpowers:executing-plans 或 superpowers:subagent-driven-development 逐项完成，复选框记录进度。

**目标**　用本机已有文章导出精简候选，再把人工选择结果渲染成可检查的 Markdown 简报。全程离线，不改变正式阅读历史。

**架构**　Python 只读打开采集库，导出候选时带上稳定编号和内容摘要值。导入选择时核对来源和原文片段。以后由 Agent 替换人工选择步骤。

**技术栈**　现有 Python 3.12 虚拟环境、标准库 sqlite3、json、hashlib、argparse、unittest。

**依据**　[分阶段计划的阶段 1](../../../ROADMAP.md)。本计划仅覆盖离线预览。真实模型效果、费用和反馈单独验收。

## 全局约束

- 全部路径相对于仓库根目录。沿用 `collect.py` 的 `articles` 表，不触碰 `smoke.sqlite3`。临时测试库使用 `tempfile.TemporaryDirectory`。
- 输入输出文件用 UTF-8。个人候选、选择和简报都放入 Git 忽略的 `local/`。示例正文用合成内容。
- 简报允许 0～5 条，无新进展时不拼凑。正式发布前还须人工核实语义和增量，片段匹配只能验证出处。

## 重点复核

| 现场情况 | 应有表现 | 对应任务 |
|---|---|---|
| 数据库路径拼错 | 报错，不创建空库 | 1 |
| 只有标题，或摘录前有网站模板 | 标出证据级别，元数据不作为正文，去掉已知模板行 | 1 |
| 导出后文章改变、编号失效或引用编造 | 拒绝整批，保留上一份预览 | 2、3 |
| 同题重复、全部看过或返回超过 5 条 | 拒绝重复事件与超量输入，空数组合法 | 2 |
| 预览反复执行或上次文件还在 | 不改数据库，不把上次结果冒充本次成功 | 3 |

## 文件与交付

新增 `brief.py` 负责候选导出、验证和渲染，新增 `test_brief.py` 放测试。修改 `.gitignore` 和 `README.md` 说明本地目录和复现步骤。阶段 1 暂不修改采集逻辑。

### 任务 1　导出可核对的短摘录

**接口**　`brief.load_candidates(db_path: Path) -> list[dict]` 按 `id` 升序读取。每项含 `id, source, title, published_at, url, body_source, excerpt, version`。版本使用原始正文 UTF-8 字节的 SHA-256 十六进制值。

- [ ] 在 `test_brief.py` 中用 `collect.SCHEMA` 和临时库构造三条记录。第一条在「Matrix 首页推荐」独立行后写 200 个「文」，第二条为仅有元数据，第三条为摘要。为 `ExportTests` 写以下断言。

```python
rows = load_candidates(self.db)
self.assertEqual([row["id"] for row in rows], [1, 2, 3])
self.assertEqual(rows[0]["excerpt"], "文" * 150)
self.assertEqual(rows[1]["excerpt"], "")
self.assertEqual(rows[2]["body_source"], "summary")
missing = self.db.with_name("missing.sqlite3")
with self.assertRaises(sqlite3.OperationalError):
    load_candidates(missing)
self.assertFalse(missing.exists())
```

- [ ] 运行 `.\.venv\Scripts\python.exe -m unittest -v test_brief.ExportTests`，确认因尚无导出功能失败。
- [ ] 在 `brief.py` 以 `mode=ro` 打开数据库。先去空行及匹配完整行的已知站点模板，再截取 150 字。保留原文供核对。将 `local/` 加入 `.gitignore`。
- [ ] 重跑同一命令，预期全部通过。单独提交导出逻辑、忽略规则和测试。

### 任务 2　检查选择结果，生成预览

**接口**　`brief.render_preview(db_path: Path, picks: list[dict]) -> str`。每项含 `id, version, event, quote, change, why`。其中 `event` 是本批同题报道共用的事件标识，`quote` 为连续原文，`change` 为新事实或「首次收录」，`why` 为推荐理由。来源和网址始终从本机库读取。

- [ ] 在 `PreviewTests` 中准备编号为 1 的文章，正文含「新增离线运行」，网址为 `https://example.org/a`。准备同题的编号 2 和只有标题的编号 3，用各自正确的版本值构造 `self.pick`、`self.same_event`、`self.metadata`。

```python
page = render_preview(self.db, [self.pick])
self.assertIn("https://example.org/a", page)
self.assertIn("新增离线运行", page)
self.assertIn(self.pick["why"], page)
self.assertIn("没有新进展", render_preview(self.db, []))
for invalid in (
    [dict(self.pick, id=999)], [dict(self.pick, version="expired")],
    [dict(self.pick, quote="凭空增加的结论")], [self.metadata],
    [self.pick, self.same_event], [self.pick, self.pick],
):
    with self.assertRaises(ValueError):
        render_preview(self.db, invalid)
```

- [ ] 另建 6 条不同来源编号、不同事件的有效样例 `six`，验证 `render_preview(self.db, six[:5])` 能生成 5 个条目，`self.assertRaises(ValueError, render_preview, self.db, six)` 通过。
- [ ] 运行 `.\.venv\Scripts\python.exe -m unittest -v test_brief.PreviewTests`，确认渲染功能缺失导致失败。
- [ ] 在 `brief.py` 校验必填非空字段、编号、版本、引用、事件唯一性和条数。每条渲染为一个二级标题，显示来源、链接、原文片段、增量、推荐理由及证据级别。遇到错误给出条目位置并拒绝输出。
- [ ] 重跑测试，预期全部通过。单独提交渲染逻辑和测试。

### 任务 3　复现一次离线演示

**接口**　`brief.main(argv: list[str]) -> int`。命令使用 `export` 或 `preview`，均接收 `--db` 和 `--out`，预览另接收 `--picks`。成功返回 0，文件或选择错误返回非零并写入标准错误。

- [ ] 新增 `CliTests`。临时库中放入文章，`args` 指向有效选择及临时输出文件 `out`，`picks` 为该选择文件的路径。

```python
before = self.db.read_bytes()
self.assertEqual(main(args), 0)
first = out.read_bytes()
self.assertEqual(main(args), 0)
self.assertEqual(out.read_bytes(), first)
picks.write_text("not JSON", encoding="utf-8")
self.assertNotEqual(main(args), 0)
self.assertEqual(out.read_bytes(), first)
self.assertEqual(self.db.read_bytes(), before)
```

- [ ] 运行 `.\.venv\Scripts\python.exe -m unittest -v test_brief.CliTests`，确认命令入口尚未实现。
- [ ] 实现命令入口，创建输出目录。验证完再写同目录临时文件并原子替换，避免留下半份简报。失败时提示上一次成功输出仍保留。
- [ ] 运行 `.\.venv\Scripts\python.exe -m unittest discover -v`，预期全部通过。更新 README，单独提交命令入口、测试和说明。
- [ ] 用下列两条命令复核真实样本。在两次命令之间根据导出文件和本地原文手工填写 `local/picks.json`。选择格式见任务 2。

```powershell
.\.venv\Scripts\python.exe brief.py export --db articles.sqlite3 --out local/candidates.json
.\.venv\Scripts\python.exe brief.py preview --db articles.sqlite3 --picks local/picks.json --out local/brief.md
```

**通过条件**　现有库不变时导出 15 条，预览选中项与原文一致。改用 `[]` 后显示「没有新进展」。保存人工参照，供下一次真实模型对照。此处命令均为计划中的接口。
