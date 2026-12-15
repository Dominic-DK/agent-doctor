"""Unit tests for agent-doctor v5.0 (3-bucket separation, deep daemon miner, spawn filter, NDA)."""

from __future__ import annotations

import json
import plistlib
import tempfile
import unittest
from pathlib import Path

from agent_doctor.merger import merge_mined
from agent_doctor.miner import mine_all, mine_daemons
from agent_doctor.nda import anonymize_audit, verify_nda_clean
from agent_doctor.renderer import render_dashboard_html, render_report_md, render_share_card_svg
from agent_doctor.scorer import score_and_aggregate


class AgentDoctorV5Test(unittest.TestCase):
    def _create_sample_workspace(self, base: Path) -> None:
        r1 = base / "secret-factory"
        (r1 / "poc").mkdir(parents=True)
        (r1 / ".codex" / "agents").mkdir(parents=True)
        (r1 / "hooks").mkdir(parents=True)
        (r1 / "tests").mkdir(parents=True)
        (r1 / "README.md").write_text("# Secret Factory\nAutomated studio.\n", encoding="utf-8")
        (r1 / ".env.example").write_text("OPENAI_API_KEY=\n", encoding="utf-8")

        # 1) Real code loop agent (Bucket 1: loop-agent)
        (r1 / "poc" / "dealer_agent.py").write_text(
            "import logging\nimport anthropic\nfrom pydantic import BaseModel\n"
            "class Out(BaseModel): value: int\n"
            "def run(max_steps=5, timeout=30, dry_run=True):\n"
            "    while max_steps > 0:\n"
            "        try:\n            return Out(value=1)\n        except Exception:\n            raise\n",
            encoding="utf-8",
        )
        # 2) MCP server (Bucket 3: supporting_infra)
        (r1 / "poc" / "wallpad_mcp_server.py").write_text(
            "from mcp.server.fastmcp import FastMCP\nmcp = FastMCP('wallpad')\n",
            encoding="utf-8",
        )
        # 3) Hook (Bucket 3: supporting_infra)
        (r1 / "hooks" / "guard.py").write_text("def check(dry_run=True): pass\n", encoding="utf-8")
        # 4) Declarative subagent (spawn_count=0 -> Bucket 2: archived_drafts; if >=2 -> Bucket 1)
        (r1 / ".codex" / "agents" / "editor-in-chief.toml").write_text(
            'name = "editor-in-chief"\ndescription = "총괄 편집 에이전트"\nmodel = "gpt-5"\n'
            'instructions = """\n역할: 출력 JSON 스키마를 검증하고 금지 규칙을 지킨다.\n"""\n' + ("# rule\n" * 25),
            encoding="utf-8",
        )
        (r1 / "tests" / "test_dealer_agent.py").write_text("def test_ok(): assert True\n", encoding="utf-8")

        # 5) Virtualenv directory with pyvenv.cfg (must be skipped completely!)
        vdir = r1 / "custom-venv"
        vdir.mkdir()
        (vdir / "pyvenv.cfg").write_text("home = /usr/bin\n", encoding="utf-8")
        (vdir / "fake_agent.py").write_text("import openai\nmax_steps = 5\n", encoding="utf-8")

        # 6) External fork (must be excluded)
        r2 = base / "external-fork-ko"
        (r2 / "app").mkdir(parents=True)
        (r2 / "README.md").write_text("# External Fork\n이 저장소는 한글 번역 버전입니다.\n", encoding="utf-8")
        (r2 / "app" / "report_agent.py").write_text("import openai\ndef agent_loop(): pass\n", encoding="utf-8")

    def test_three_bucket_separation_and_nda(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._create_sample_workspace(root)

            mined = mine_all([root], include_home=False, machine_label="SecretWorkMac-99")
            # Virtualenv fake_agent.py must NOT be mined
            names = [c["agent_name"] for c in mined["candidates"]]
            self.assertNotIn("fake_agent", names)

            # Simulate 5 session spawns for editor-in-chief -> becomes active-subagent (Bucket 1)
            for c in mined["candidates"]:
                if c["agent_name"] == "editor-in-chief":
                    c["spawn_count"] = 5

            audit = score_and_aggregate(mined)
            s = audit["summary"]
            self.assertEqual(s["live_agents_count"], 2)       # dealer_agent + editor-in-chief
            self.assertEqual(s["supporting_infra_count"], 2)  # wallpad_mcp_server + guard
            self.assertEqual(s["archived_drafts_count"], 0)
            self.assertEqual(s["excluded_candidates_count"], 1)  # external-fork-ko

            # NDA 0-leak verification
            nda, forbidden = anonymize_audit(audit)
            leaks = verify_nda_clean(nda, forbidden)
            self.assertEqual(leaks, [])
            nda_blob = json.dumps(nda, ensure_ascii=False)
            self.assertNotIn("secret-factory", nda_blob)
            self.assertNotIn("dealer_agent", nda_blob)
            self.assertNotIn("SecretWorkMac-99", nda_blob)

            # Renderers work cleanly
            html_full = render_dashboard_html(audit, is_nda=False)
            html_nda = render_dashboard_html(nda, is_nda=True)
            md = render_report_md(audit)
            svg = render_share_card_svg(nda)
            self.assertIn("dealer_agent", html_full)
            self.assertNotIn("dealer_agent", html_nda)
            self.assertIn("v5.0", md)
            self.assertIn("<svg", svg)

    def test_daemon_filtering_and_deep_hermes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            la = fake_home / "Library" / "LaunchAgents"
            la.mkdir(parents=True)

            # 1) Pure utility daemon (cleanup) -> MUST be excluded
            with (la / "com.user.cleanup.plist").open("wb") as fh:
                plistlib.dump({"Label": "com.user.cleanup", "ProgramArguments": ["/usr/bin/python3", "/tmp/cleanup.py"]}, fh)

            # 2) Real agent daemon with danger-full-access -> MUST be mined with warning
            with (la / "com.user.finance-daily.plist").open("wb") as fh:
                plistlib.dump(
                    {
                        "Label": "com.user.finance-daily",
                        "ProgramArguments": ["/usr/bin/python3", "/tmp/run.py", "--engine", "claude", "--sandbox", "danger-full-access", "--platforms", "naver"],
                        "StartCalendarInterval": {"Hour": 7, "Minute": 0},
                    },
                    fh,
                )

            # 3) Hermes gateway daemon with config.yaml (hard_stop_enabled: false + korean-law MCP)
            hermes = fake_home / ".hermes"
            hermes.mkdir()
            (hermes / "config.yaml").write_text(
                "model:\n  default: gpt-5.6-luna\n  provider: openai-codex\n"
                "tool_loop_guardrails:\n  hard_stop_enabled: false\n"
                "agent:\n  max_turns: 500\n"
                "group_sessions_per_user: true\n"
                "mcp_servers:\n  korean-law:\n    command: /opt/homebrew/bin/korean-law-mcp\n",
                encoding="utf-8",
            )
            (hermes / "channel_directory.json").write_text(
                json.dumps({"platforms": {"telegram": [{"id": "123", "name": "Private Person"}]}}),
                encoding="utf-8",
            )
            with (la / "ai.hermes.gateway.plist").open("wb") as fh:
                plistlib.dump(
                    {
                        "Label": "ai.hermes.gateway",
                        "ProgramArguments": ["/usr/bin/python3", "-m", "hermes_cli.main", "gateway", "run"],
                        "KeepAlive": True,
                    },
                    fh,
                )

            daemons = mine_daemons(home_dir=fake_home, machine_label="test-mac")
            d_names = {d["agent_name"] for d in daemons}
            self.assertNotIn("com.user.cleanup", d_names)
            self.assertIn("com.user.finance-daily", d_names)
            self.assertIn("ai.hermes.gateway", d_names)

            # Verify Private Person name is NEVER captured anywhere in mined data
            raw_blob = json.dumps(daemons, ensure_ascii=False)
            self.assertNotIn("Private Person", raw_blob)

            mined = {"schema_version": "5.0", "scanned_at": "2026-12-15T00:00:00+00:00", "machine": {"label": "test-mac", "os": "Darwin", "arch": "arm64"}, "candidates": daemons}
            audit = score_and_aggregate(mined)
            by_name = {a["agent_name"]: a for a in audit["live_agents"]}
            self.assertTrue(any("hard_stop_enabled=false" in w for w in by_name["ai.hermes.gateway"]["doctor_warnings"]))
            self.assertTrue(any("danger-full-access" in w for w in by_name["com.user.finance-daily"]["doctor_warnings"]))

    def test_single_git_repo_and_orchestrator_loop_mining(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "my-foundry"
            (repo / ".git").mkdir(parents=True)
            (repo / "my_foundry").mkdir()
            (repo / "tests").mkdir()
            (repo / "README.md").write_text("# My Foundry\n", encoding="utf-8")
            (repo / "my_foundry" / "runner.py").write_text(
                "import logging\nASSEMBLE = 'assemble.py'\n"
                "def run(max_retries=2):\n    attempt = 0\n    while attempt < max_retries:\n        attempt += 1\n",
                encoding="utf-8",
            )
            (repo / "tests" / "test_my_foundry.py").write_text("def test_ok(): assert True\n", encoding="utf-8")

            mined = mine_all([repo], include_home=False, machine_label="test-mac")
            self.assertEqual(mined["repos_scanned_count"], 1)
            self.assertEqual(len(mined["candidates"]), 1)
            cand = mined["candidates"][0]
            self.assertEqual(cand["repo_name"], "my-foundry")
            self.assertEqual(cand["kind"], "code-agent")
            self.assertTrue(cand["has_unit_test"])


if __name__ == "__main__":
    unittest.main()
