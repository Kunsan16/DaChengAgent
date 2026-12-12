import json
import sqlite3
from contextlib import closing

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
                    quote="新增离线运行", summary="工具支持离线运行。", why="适合本地使用。")])), self.usage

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
