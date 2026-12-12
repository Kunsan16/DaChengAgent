import json
import sqlite3
from contextlib import closing
from unittest.mock import patch
from types import SimpleNamespace

import agent
from test_brief import Sample


class AgentTests(Sample):
    profile = {"topics": ["AI 工具"], "notes": "私人笔记"}
    usage = dict(input=101, output=7, cached=20)

    def setUp(self):
        super().setUp()
        self.log = self.root / "usage.sqlite3"
        self.calls = []

    def respond(self, prompt):
        self.calls.append(prompt)
        if len(self.calls) == 1:
            return '{"ids":[1]}', self.usage
        return json.dumps(dict(picks=[dict(id=1, event="离线", title_zh="本地工具",
                    quote="新增离线运行功能", summary="工具支持离线运行。", why="适合本地使用。")])), self.usage

    def run_agent(self, history=None, budget=20, answer=None):
        return agent.select(self.db, self.profile, [] if history is None else history, self.log,
                            budget=budget, invoke=answer or self.respond)

    def test_filter_then_verify_and_reuse(self):
        picks = self.run_agent()
        self.assertEqual([p["id"] for p in picks], [1])
        self.assertIn("首次收录", picks[0]["change"])
        self.assertNotIn("新增离线运行", self.calls[0])
        self.assertNotIn("私人笔记", self.calls[0])
        self.assertIn("新增离线运行", self.calls[1])
        self.assertNotIn("工具 8", self.calls[1])
        self.assertEqual(self.run_agent(), picks)
        self.assertEqual(len(self.calls), 2)
        with closing(sqlite3.connect(self.log)) as db:
            self.assertEqual(db.execute("SELECT sum(input),sum(output),sum(cached) FROM calls").fetchone(),
                             (202, 14, 40))

    def test_seen_all_is_free(self):
        from brief import load_candidates
        self.assertEqual(self.run_agent(load_candidates(self.db)), [])
        self.assertEqual(self.calls, [])

    def test_reject_quote_omitted_from_review(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE articles SET body=? WHERE id=1", ("文" * 16001 + "新增离线运行功能",))
        with self.assertRaisesRegex(ValueError, "片段"):
            self.run_agent()

    def test_quota_after_partial_message_remains_reserved(self):
        response = SimpleNamespace(finish_reason="error", events=[
            dict(type="assistant/message", data={}),
            dict(type="turn/end", data=dict(reason=dict(error=dict(code="QUOTA"))))])
        with self.assertRaises(ValueError):
            agent.response_data(response)
        with self.assertRaises(agent.QuotaError):
            response.events.pop(0)
            agent.response_data(response)

    def test_locked_page_restores_selection(self):
        previous = self.root / "selection.json"
        previous.write_text("[]", encoding="utf-8")
        (self.root / "brief.md").mkdir()
        with patch.object(agent, "LOCAL", self.root), self.assertRaises(OSError):
            agent.publish([{"id": 99}], "changed")
        self.assertEqual(previous.read_text(encoding="utf-8"), "[]")

    def test_budget(self):
        with self.assertRaisesRegex(ValueError, "预算"):
            self.run_agent(budget=0)
        self.assertEqual(self.calls, [])

    def test_untrusted_ids_and_unknown_usage(self):
        with self.assertRaises(ValueError):
            self.run_agent(answer=lambda p: ('{"ids":[999]}', self.usage))
        with self.assertRaises(ValueError):
            self.run_agent(answer=lambda p: ('{"ids":[]}', None))

    def test_reject_bad_evidence(self):
        responses = iter(['{"ids":[1]}', json.dumps(dict(picks=[dict(id=1, event="x",
            title_zh="备注", quote="凭空捏造的证据", summary="没有", why="原因")]))])
        with self.assertRaises(ValueError):
            self.run_agent(answer=lambda p: (next(responses), self.usage))


    def test_dsh_usage(self):
        event = dict(type="assistant/message", data=dict(usage={
            "inputTokens": 101, "outputTokens": 7, "cacheReadTokens": 20, "totalTokens": 128}))
        self.assertEqual(agent.tokens([event]), dict(input=121, output=7, cached=20))
        self.assertIsNone(agent.tokens([]))


    def test_quota_is_not_billed_as_usage(self):
        def unavailable(prompt):
            raise agent.QuotaError("QUOTA")
        with self.assertRaises(agent.QuotaError):
            self.run_agent(answer=unavailable)
        with closing(sqlite3.connect(self.log)) as db:
            self.assertEqual(db.execute("SELECT status,cost,input FROM calls").fetchone(),
                             ("quota", 0, None))

    def test_offline_miss_has_no_reservation(self):
        with self.assertRaisesRegex(ValueError, "缓存"):
            agent.select(self.db, self.profile, [], self.log, 20, None)
        with closing(sqlite3.connect(self.log)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM calls").fetchone(), (0,))


    def test_topic_check_uses_source_not_generated_reasons(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE articles SET title='Windows 邮件教程' WHERE id=1")
            db.execute("UPDATE articles SET title='A new GitHub CLI' WHERE id=3")
            db.execute("UPDATE articles SET title='AI 编程与工具' WHERE id=4")
        picks = [dict(id=n, why="AI", title_zh="虚构 AI 关联") for n in (1, 3, 4)]
        rules = {"AI": ["AI"], "编程": ["编程", "github cli"]}
        result = agent.check_topics(self.db, picks, rules)
        self.assertEqual([p["id"] for p in result], [4, 3])
        self.assertEqual(agent.check_topics(self.db, picks, {}), picks)
