"""Run with python -m unittest discover -s tests -v. No network or paid requests."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import council
import picker
import providers
import setup_hook


class Offline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        data = home / "roundtable"
        self.home = home
        for mod, attrs in [
            (
                picker,
                dict(
                    HOME=home,
                    DATA=data,
                    CFG=home / "config.toml",
                    SETTINGS=data / "config.json",
                    PROFILE_DIR=data / "chats",
                ),
            ),
            (setup_hook, dict(HOOKS=home / "hooks.json")),
        ]:
            ctx = patch.multiple(mod, **attrs)
            ctx.start()
            self.addCleanup(ctx.stop)
        self.event = dict(session_id=str(uuid.uuid4()), model="gpt-4.1-mini")
        self.calls = []
        self.settings = picker.load()

    def fake(self, name, model, prompt, high, strict, sid):
        self.calls.append((name, model, prompt))
        if "Peers: " not in prompt:
            return name + " recommends a narrower test with a reproducible baseline."
        peers = json.loads(prompt.split("\nPeers: ")[-1])
        self.assertNotIn(name, peers)
        return json.dumps(
            {
                k: dict(
                    quote=v[:16],
                    problem="No threshold",
                    revision="Add an acceptance threshold.",
                )
                for k, v in peers.items()
            }
        )

    def submit(self, text):
        return council.handle(dict(self.event, prompt=text), self.fake)

    def test_default_and_per_chat(self):
        self.assertIsNone(self.submit("hello"))
        self.submit("@mode quick")
        self.submit("check this")
        self.assertEqual(len(self.calls), 2)
        self.assertIsNone(self.submit("@solo check this"))
        self.assertEqual(picker.settings(str(uuid.uuid4()))["mode"], "manual")
        self.submit("@mode reset")
        self.assertIsNone(self.submit("hello"))

    def test_families(self):
        for family in picker.KEYS:
            result = council.run(
                "test", "quick", self.settings[family], self.settings, call=self.fake
            )
            self.assertEqual(set(result["drafts"]), set(picker.KEYS) - {family})
            self.assertTrue(result["complete"])

    def test_deep(self):
        self.submit("@deep check my logic")
        self.assertEqual(len(self.calls), 6)

    def test_six_critiques(self):
        d = council.run(
            "test", "drafts", self.event["model"], self.settings, call=self.fake
        )
        self.assertTrue(d["complete"])
        self.assertEqual(sum(map(len, d["reviews"].values())), 6)

    def test_wrong_quotes(self):
        def wrong(*a):
            text = self.fake(*a)
            return text.replace("recomm", "invented") if "Peers: " in a[2] else text

        d = council.run(
            "test", "drafts", self.event["model"], self.settings, call=wrong
        )
        self.assertFalse(d["complete"])

    def test_no_substitution(self):
        def absent(*args):
            if args[0] == "CLAUDE":
                raise TimeoutError("do not echo this")
            return self.fake(*args)

        d = council.run(
            "test", "drafts", self.event["model"], self.settings, call=absent
        )
        self.assertFalse(d["complete"])
        self.assertEqual(d["reviews"], {})
        self.assertEqual(d["errors"]["drafts.CLAUDE"], "TimeoutError")
        self.assertEqual(len(self.calls), 2)

    def test_sensitive(self):
        self.submit("@deep password=example")
        self.submit("@roundtable " + "a" * 16001)
        self.assertFalse(self.calls)

    def test_history(self):
        sid = self.event["session_id"]
        path = self.home / "sessions" / ("rollout-sample-" + sid + ".jsonl")
        path.parent.mkdir()
        self.event["transcript_path"] = str(path)
        rows = [dict(type="session_meta", payload=dict(id=sid))]
        for question in (
            "@deep good",
            "@solo private",
            "@roundtable password=example",
            "ordinary",
        ):
            rows.extend(
                [
                    dict(
                        type="event_msg", payload=dict(type="task_started", turn_id="1")
                    ),
                    dict(
                        type="response_item",
                        payload=dict(
                            type="message",
                            role="user",
                            content=[dict(type="input_text", text=question)],
                        ),
                    ),
                    dict(
                        type="event_msg",
                        payload=dict(
                            type="task_complete",
                            turn_id="1",
                            last_agent_message="answer",
                        ),
                    ),
                ]
            )
        path.write_text("".join(json.dumps(x) + "\n" for x in rows), encoding="utf8")
        self.assertEqual(council.history(self.event, 0), [])
        self.assertEqual(
            council.history(self.event, 4),
            [dict(user="@deep good", assistant="answer")],
        )
        self.assertEqual(
            council.history(dict(self.event, session_id=str(uuid.uuid4())), 4), []
        )

    def test_endpoints(self):
        with patch.dict(
            os.environ,
            {"ROUNDTABLE_" + k + "_KEY": "placeholder" for k in picker.KEYS},
            clear=True,
        ):
            for k, tail in zip(
                picker.KEYS, ["/responses", "/messages", ":generateContent"]
            ):
                req = providers.request_for(k, self.settings[k], "test", True)
                self.assertTrue(req.full_url.endswith(tail))
                self.assertNotIn("placeholder", req.full_url)
            os.environ["ROUNDTABLE_GPT_BASE"] = "http://example.invalid"
            with self.assertRaises(providers.Unavailable):
                providers.request_for("GPT", "test", "test")

    def test_protocols(self):
        a = dict(
            status="completed",
            output=[
                dict(type="message", content=[dict(type="output_text", text="OK")])
            ],
        )
        b = dict(content=[dict(type="text", text="OK")])
        c = dict(
            candidates=[
                dict(
                    finishReason="STOP",
                    content=dict(
                        parts=[dict(thought=True, text="discard"), dict(text="OK")]
                    ),
                )
            ]
        )
        for k, r in zip(picker.KEYS, (a, b, c)):
            self.assertEqual(providers.parse(k, r), "OK")

    def test_usage_isolation(self):
        sid = self.event["session_id"]
        providers.log_usage(
            sid,
            "GEMINI",
            "one",
            dict(usageMetadata=dict(promptTokenCount=7, totalTokenCount=17)),
        )
        providers.log_usage(sid, "GEMINI", "two", {})
        self.assertEqual(providers.totals(sid)["one"]["output_tokens"], 10)
        self.assertEqual(providers.totals(sid)["two"]["unknown"], 1)
        self.assertFalse(providers.totals(str(uuid.uuid4())))

    def test_install_remove(self):
        path = setup_hook.HOOKS
        other = {"hooks": [dict(type="command", command="echo example")]}
        orig = {"hooks": {"UserPromptSubmit": [other]}}
        path.write_text(json.dumps(orig))
        self.assertTrue(setup_hook.update())
        self.assertFalse(setup_hook.update())
        self.assertTrue(setup_hook.update(True))
        self.assertEqual(json.loads(path.read_text()), orig)

    def test_hook_without_credentials(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("ROUNDTABLE_")}
        env["CODEX_HOME"] = str(self.home)
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(picker.ROOT / "hook.py")],
            env=env,
            input=json.dumps(dict(self.event, prompt="@roundtable hello")).encode(),
            stdout=subprocess.PIPE,
            check=True,
        )
        ctx = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Missing ROUNDTABLE_CLAUDE_KEY", ctx)
        self.assertIn("Missing ROUNDTABLE_GEMINI_KEY", ctx)
