"""单测：key_state 枚举、public_reason、block_reason 优先级与 driver_state 模式。"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import agency_store as db
from backend.brain import KeyState, key_state, public_reason
from backend.common import catalog
from backend.director import Director, clean_fallback
from backend.recovery import Recovery
from backend.store import ProfileStore
from backend.world import World


class KeyStateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)
        self.keyfile = self.dir / "deepseek.key"
        self.env = patch.dict(os.environ, {}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop("DEEPSEEK_API_KEY", None)
        os.environ.pop("BAY_AGENT_DISABLED", None)
        os.environ["BAY_AGENT_KEY_FILE"] = str(self.keyfile)

    def test_env_key(self):
        os.environ["DEEPSEEK_API_KEY"] = "  sk-env-0123456789abcdef  "
        state = key_state()
        self.assertEqual(state.source, "env")
        self.assertEqual(state.key, "sk-env-0123456789abcdef")
        self.assertIsNone(state.reason)

    def test_file_key(self):
        self.keyfile.write_text("sk-file-0123456789abcdef\n", encoding="utf8")
        state = key_state()
        self.assertEqual(state.source, "file")
        self.assertEqual(state.key, "sk-file-0123456789abcdef")
        self.assertIsNone(state.reason)

    def test_missing_file(self):
        state = key_state()
        self.assertEqual(state.source, "none")
        self.assertEqual(state.key, "")
        self.assertIn("未找到密钥文件", state.reason)

    def test_empty_file(self):
        self.keyfile.write_text("  \n", encoding="utf8")
        state = key_state()
        self.assertEqual(state.source, "none")
        self.assertIn("密钥文件为空", state.reason)

    def test_bad_file(self):
        self.keyfile.write_text("line1\nline2\n", encoding="utf8")
        self.assertIn("密钥文件格式无效", key_state().reason)
        self.keyfile.write_text("short", encoding="utf8")
        self.assertIn("密钥文件格式无效", key_state().reason)

    def test_disabled(self):
        os.environ["DEEPSEEK_API_KEY"] = "sk-env-0123456789abcdef"
        os.environ["BAY_AGENT_DISABLED"] = "1"
        state = key_state()
        self.assertEqual(state.source, "none")
        self.assertEqual(state.key, "")
        self.assertIn("BAY_AGENT_DISABLED", state.reason)

    def test_reason_never_exposes_secret(self):
        self.keyfile.write_text("short", encoding="utf8")
        state = key_state()
        self.assertNotIn("short", state.reason or "")

    def test_public_reason_hides_path(self):
        self.keyfile.write_text("", encoding="utf8")
        state = key_state()
        hidden = public_reason(state.reason)
        self.assertEqual(hidden, "服务端未配置模型密钥")
        self.assertNotIn(str(self.keyfile), hidden or "")
        self.assertIsNone(public_reason(None))


class DriverStateTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = ProfileStore(Path(temp.name) / "driver.db")
        self.engine = self.store.engine
        self.addCleanup(self.engine.dispose)
        self.w = World(catalog())
        self.w.recovery = Recovery(self.w, self.store)
        self.d = self.w.director = Director(self.w)
        self.d.allow_models = True
        await self.d.start()
        self.k = "Mia"
        self.p = self.d.locals[self.k]
        self.policy = self.d.policies[self.k]

    def test_paused_and_manual(self):
        self.p.autonomous = False
        self.assertEqual(self.d.driver_state(self.k, self.p)["mode"], "paused")
        self.assertEqual(self.d.driver(self.k, self.p), "已暂停")
        self.d.driver_state("missing", type("P", (), {"autonomous": False})())
        self.assertEqual(
            self.d.driver_state("other", type("P", (), {"autonomous": False})())["mode"],
            "manual",
        )

    def test_idle_when_no_mind(self):
        self.p.autonomous = True
        self.d.minds.pop(self.k, None)
        try:
            state = self.d.driver_state(self.k, self.p)
            self.assertEqual(state["mode"], "idle")
            self.assertEqual(self.d.driver(self.k, self.p), "未绑定")
        finally:
            self.d.minds[self.k] = self.d.minds.get(self.k)

    def test_thinking(self):
        self.d.minds[self.k].pending = object()
        self.assertEqual(self.d.driver_state(self.k, self.p)["mode"], "thinking")
        self.assertEqual(self.d.driver(self.k, self.p), "思考中")
        self.d.minds[self.k].pending = None

    def test_error_heartbeat(self):
        self.d.minds[self.k].heartbeat = db.now() - 100
        self.assertEqual(self.d.driver_state(self.k, self.p)["mode"], "error")
        self.assertEqual(self.d.driver(self.k, self.p), "调度异常")

    def test_block_reason_priority(self):
        self.d.allow_models = False
        self.d.config["models"] = False
        self.assertEqual(
            self.d.block_reason(self.k, self.policy), "单机版仅使用本地规则"
        )
        self.d.allow_models = True
        self.assertEqual(self.d.driver_state(self.k, self.p)["mode"], "rules")
        self.assertEqual(self.d.driver(self.k, self.p), "本地降级")

        self.d.config["models"] = True
        bad_policy = dict(self.policy, model=False)
        self.assertEqual(self.d.block_reason(self.k, bad_policy), "该角色未授权模型规划")

        self.w.brain.key = ""
        self.assertEqual(self.d.block_reason(self.k, self.policy), "服务端未配置模型密钥")

        self.w.brain.key = "sk-test-0123456789abcdef"
        self.d.config["hourly"] = 0
        self.assertEqual(
            self.d.block_reason(self.k, self.policy), "每小时自动调用额度为零"
        )

        self.d.config["hourly"] = 600
        self.d.config["dayCost"] = 0
        self.assertEqual(
            self.d.block_reason(self.k, self.policy), "未设置每日模型费用上限"
        )

        self.d.config["dayCost"] = 1.0
        self.assertIsNone(self.d.block_reason(self.k, self.policy))
        m = self.d.minds[self.k]
        m.fallback = "已用完本小时模型额度"
        self.assertEqual(
            self.d.block_reason(self.k, self.policy), "已用完本小时模型额度"
        )
        m.fallback = "当日模型预算不足"
        self.assertEqual(self.d.block_reason(self.k, self.policy), "当日模型预算不足")
        m.fallback = ""

    def test_model_and_rules_label(self):
        self.d.config["models"] = True
        self.d.config["dayCost"] = 1.0
        self.w.brain.key = "sk-test-0123456789abcdef"
        m = self.d.minds[self.k]
        m.source = "DeepSeek"
        m.fallback = ""
        state = self.d.driver_state(self.k, self.p)
        self.assertEqual(state["mode"], "model")
        self.assertEqual(self.d.driver(self.k, self.p), "DeepSeek")
        m.source = "本地规则"
        self.assertEqual(self.d.driver_state(self.k, self.p)["mode"], "rules")
        self.assertEqual(self.d.driver(self.k, self.p), "本地规则")

    def test_clean_fallback_enum(self):
        self.assertEqual(clean_fallback("模型服务 HTTP 401"), "模型密钥无效")
        self.assertEqual(clean_fallback("模型服务 HTTP 402"), "模型余额不足")
        self.assertEqual(clean_fallback("模型服务 HTTP 429"), "模型限流")
        self.assertEqual(clean_fallback("模型服务 HTTP 500"), "模型响应无效")
        self.assertEqual(clean_fallback("模型超时"), "模型网络超时")
        self.assertEqual(clean_fallback("模型连接或返回格式异常"), "模型响应无效")
        self.assertEqual(clean_fallback("达到每小时限额"), "已用完本小时模型额度")
        self.assertEqual(clean_fallback("今日剩余预算不足"), "当日模型预算不足")
        self.assertEqual(clean_fallback("未获得模型调用额度"), "未获得模型额度")
        self.assertEqual(clean_fallback(""), "")
        self.assertEqual(clean_fallback("内部堆栈细节"), "模型响应无效")

    def test_key_state_apply(self):
        self.w.brain.apply(KeyState("sk-test-0123456789abcdef", "file", None))
        self.assertEqual(self.w.brain.key_state.source, "file")
        self.assertEqual(self.w.brain.key, "sk-test-0123456789abcdef")
        self.w.brain.key = "x"
        self.assertEqual(self.w.brain.key_state.source, "env")
        self.assertIsNone(self.w.brain.key_state.reason)


if __name__ == "__main__":
    unittest.main()
