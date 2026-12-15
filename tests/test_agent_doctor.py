"""Unit tests for agent-doctor scanner, scorer, NDA scrubber, and merger."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from agent_doctor.analyzer import analyze_discovery
from agent_doctor.discover import discover_all
from agent_doctor.merger import merge_audits
from agent_doctor.nda import anonymize_audit, verify_nda_clean
from agent_doctor.renderer import render_dashboard_html, render_report_md, render_share_card_svg
from agent_doctor.scorer import score_and_aggregate


class AgentDoctorTest(unittest.TestCase):
    def _create_sample_workspace(self, base: Path) -> None:
        # 1. Strong harness + CLI agent repo
        r1 = base / "secret-corp-agent"
        (r1 / "tests").mkdir(parents=True)
        (r1 / "hooks").mkdir(parents=True)
        (r1 / "README.md").write_text("# Secret Corp Agent\nAutomates internal review workflows with typed contracts.\n", encoding="utf-8")
        (r1 / "CLAUDE.md").write_text("# Harness Rules\n", encoding="utf-8")
        (r1 / "SKILL.md").write_text("# Skill\n", encoding="utf-8")
        (r1 / "pyproject.toml").write_text("[project]\nname='secret-corp-agent'\n", encoding="utf-8")
        (r1 / ".env.example").write_text("OPENAI_API_KEY=\n", encoding="utf-8")
        (r1 / "main.py").write_text(
            "import argparse, logging\nfrom pydantic import BaseModel\nimport anthropic\n"
            "class Out(BaseModel): value: int\n"
            "def run(max_steps=5, timeout=30, dry_run=True):\n"
            "    try:\n        return Out(value=1)\n    except Exception:\n        raise\n",
            encoding="utf-8",
        )
        (r1 / "hooks" / "guard.py").write_text("def check(dry_run=True): pass\n", encoding="utf-8")
        (r1 / "tests" / "test_main.py").write_text("import pytest\ndef test_ok(): assert True\n", encoding="utf-8")

        # 2. Multi-channel bot with weak controls
        r2 = base / "discord-helper-bot"
        r2.mkdir(parents=True)
        (r2 / "bot.py").write_text(
            "import discord, openai\n# webhook + discord.py\ndef on_msg(): pass\n",
            encoding="utf-8",
        )

        # 3. Non-agent plain static repo mentioning openai in README only (must NOT be classified as agent)
        r3 = base / "plain-notes"
        r3.mkdir(parents=True)
        (r3 / "README.md").write_text("# Notes\nMentions openai and timeout in markdown only.\n", encoding="utf-8")
        (r3 / "CLAUDE.md").write_text("# Single guide\n", encoding="utf-8")

        # 4. Ordinary Flutter consumer app with CLAUDE.md + SKILL.md (must be agent-assisted, NOT agent)
        r_app = base / "ordinary-mobile-app"
        r_app.mkdir(parents=True)
        (r_app / "pubspec.yaml").write_text("name: ordinary_app\n", encoding="utf-8")
        (r_app / "CLAUDE.md").write_text("# Dev rules\n", encoding="utf-8")
        (r_app / "SKILL.md").write_text("# Build skill\n", encoding="utf-8")

        # 5. Repo named 'determinism' to verify NDA does not false-positive on schema key 'contract_determinism'
        r4 = base / "determinism"
        r4.mkdir(parents=True)
        (r4 / "loop.py").write_text("import anthropic\ndef agent_loop(max_steps=3):\n    try:\n        return 1\n    except Exception:\n        return 0\n", encoding="utf-8")

    def test_end_to_end_and_nda_zero_leak(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._create_sample_workspace(root)

            disc = discover_all([root], include_home=False, machine_label="SecretWorkMacBook-99")
            analyzed = analyze_discovery(disc)
            audit = score_and_aggregate(analyzed)

            self.assertEqual(audit["summary"]["total_repos_scanned"], 5)
            self.assertEqual(audit["summary"]["agent_projects_count"], 3)
            self.assertEqual(audit["summary"]["agent_assisted_count"], 2)
            self.assertEqual(audit["summary"]["non_agent_repos_count"], 0)

            # Strong agent should outscore weak bot
            scores = {a["name"]: a["score"]["total"] for a in audit["agents"]}
            self.assertGreater(scores["secret-corp-agent"], scores["discord-helper-bot"])

            # NDA verification must have zero leaks
            nda, forbidden = anonymize_audit(audit)
            leaks = verify_nda_clean(nda, forbidden)
            self.assertEqual(leaks, [])
            nda_blob = json.dumps(nda, ensure_ascii=False)
            self.assertNotIn("secret-corp-agent", nda_blob)
            self.assertNotIn("SecretWorkMacBook-99", nda_blob)

            # Renderers should produce valid output
            html_full = render_dashboard_html(audit, is_nda=False)
            html_nda = render_dashboard_html(nda, is_nda=True)
            md = render_report_md(audit)
            svg = render_share_card_svg(nda)
            self.assertIn("secret-corp-agent", html_full)
            self.assertNotIn("secret-corp-agent", html_nda)
            self.assertIn("바텀업", md)
            self.assertIn("<svg", svg)

    def test_merge_two_machines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root1 = Path(tmp) / "home"
            root2 = Path(tmp) / "work"
            root1.mkdir()
            root2.mkdir()
            self._create_sample_workspace(root1)
            # Work has an extra agent
            r4 = root2 / "work-swarm-orchestrator"
            r4.mkdir()
            (r4 / "orch.py").write_text(
                "import anthropic\ndef invoke_subagent(): pass\ndef spawn_worker(): pass\nmax_steps = 10\n",
                encoding="utf-8",
            )

            a1 = score_and_aggregate(analyze_discovery(discover_all([root1], include_home=False, machine_label="home-mac")))
            a2 = score_and_aggregate(analyze_discovery(discover_all([root2], include_home=False, machine_label="work-mac")))
            merged = merge_audits([a1, a2])

            self.assertEqual(len(merged["machines"]), 2)
            self.assertEqual(merged["summary"]["agent_projects_count"], 4)
            # Re-merging should preserve all 2 machines deterministically
            remerged = merge_audits([merged, a2])
            self.assertEqual(len(remerged["machines"]), 2)


if __name__ == "__main__":
    unittest.main()
