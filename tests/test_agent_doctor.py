"""Unit tests for agent-doctor v4.0 (miner, verdicts, individual scorer, NDA, merger)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from agent_doctor.merger import merge_mined
from agent_doctor.miner import mine_all
from agent_doctor.nda import anonymize_audit, verify_nda_clean
from agent_doctor.renderer import render_dashboard_html, render_report_md, render_share_card_svg
from agent_doctor.scorer import score_and_aggregate


class AgentDoctorV4Test(unittest.TestCase):
    def _create_sample_workspace(self, base: Path) -> None:
        # 1. Multi-agent repo with code agents + declarative .codex/agents + MCP server + unit tests
        r1 = base / "secret-factory"
        (r1 / "poc").mkdir(parents=True)
        (r1 / ".codex" / "agents").mkdir(parents=True)
        (r1 / "tests").mkdir(parents=True)
        (r1 / "README.md").write_text("# Secret Factory\nAutomated studio.\n", encoding="utf-8")
        (r1 / ".env.example").write_text("OPENAI_API_KEY=\n", encoding="utf-8")
        (r1 / "poc" / "dealer_agent.py").write_text(
            "import logging\nimport anthropic\nfrom pydantic import BaseModel\n"
            "class Out(BaseModel): value: int\n"
            "def run(max_steps=5, timeout=30, dry_run=True):\n"
            "    try:\n        return Out(value=1)\n    except Exception:\n        raise\n",
            encoding="utf-8",
        )
        (r1 / "poc" / "wallpad_mcp_server.py").write_text(
            "from mcp.server.fastmcp import FastMCP\nmcp = FastMCP('wallpad')\n",
            encoding="utf-8",
        )
        (r1 / ".codex" / "agents" / "editor-in-chief.toml").write_text(
            'name = "editor-in-chief"\ndescription = "총괄 편집 에이전트"\nmodel = "gpt-5"\n'
            'instructions = """\n역할: 출력 JSON 스키마를 검증하고 금지 규칙을 지킨다.\n"""\n' + ("# rule\n" * 25),
            encoding="utf-8",
        )
        (r1 / "tests" / "test_dealer_agent.py").write_text("def test_ok(): assert True\n", encoding="utf-8")

        # 2. Forked external repo (must be excluded by fork hint or verdict)
        r2 = base / "external-fork-ko"
        (r2 / "app").mkdir(parents=True)
        (r2 / "README.md").write_text("# External Fork\n이 저장소는 한글 번역 버전입니다.\n", encoding="utf-8")
        (r2 / "app" / "report_agent.py").write_text("import openai\ndef agent_loop(): pass\n", encoding="utf-8")

        # 3. Ordinary app without agents
        r3 = base / "ordinary-app"
        r3.mkdir(parents=True)
        (r3 / "README.md").write_text("# App\nMentions openai.\n", encoding="utf-8")
        (r3 / "main.py").write_text("print('hello openai')\n", encoding="utf-8")

    def test_mine_verdicts_score_and_nda(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._create_sample_workspace(root)

            mined = mine_all([root], include_home=False, machine_label="SecretWorkMac-99")
            # 3 in secret-factory + 1 in external-fork-ko = 4 candidates
            self.assertEqual(len(mined["candidates"]), 4)

            verdicts = {
                "secret-factory::poc/dealer_agent.py": {
                    "candidate_id": "secret-factory::poc/dealer_agent.py",
                    "is_real_agent": True,
                    "ownership": "self",
                    "archetype": "pipeline-operator",
                    "role_summary": "딜러 파이프라인 에이전트",
                },
                "secret-factory::poc/wallpad_mcp_server.py": {
                    "candidate_id": "secret-factory::poc/wallpad_mcp_server.py",
                    "is_real_agent": True,
                    "ownership": "self",
                    "archetype": "bridge-toolsmith",
                    "role_summary": "월패드 MCP 서버",
                },
                "secret-factory::.codex/agents/editor-in-chief.toml": {
                    "candidate_id": "secret-factory::.codex/agents/editor-in-chief.toml",
                    "is_real_agent": True,
                    "ownership": "self",
                    "archetype": "harness-architect",
                    "role_summary": "편집장 선언형 에이전트",
                },
                "external-fork-ko::app/report_agent.py": {
                    "candidate_id": "external-fork-ko::app/report_agent.py",
                    "is_real_agent": True,
                    "ownership": "fork",
                    "archetype": "minimalist-loop",
                    "role_summary": "외부 포크",
                },
            }

            audit = score_and_aggregate(mined, verdicts=verdicts)
            self.assertEqual(audit["summary"]["total_agents_count"], 3)
            self.assertEqual(audit["summary"]["repos_with_agents_count"], 1)
            self.assertEqual(audit["summary"]["excluded_candidates_count"], 1)

            nda, forbidden = anonymize_audit(audit)
            leaks = verify_nda_clean(nda, forbidden)
            self.assertEqual(leaks, [])
            nda_blob = json.dumps(nda, ensure_ascii=False)
            self.assertNotIn("secret-factory", nda_blob)
            self.assertNotIn("dealer_agent", nda_blob)
            self.assertNotIn("SecretWorkMac-99", nda_blob)

            html_full = render_dashboard_html(audit, is_nda=False)
            html_nda = render_dashboard_html(nda, is_nda=True)
            md = render_report_md(audit)
            svg = render_share_card_svg(nda)
            self.assertIn("dealer_agent", html_full)
            self.assertIn("editor-in-chief", html_full)
            self.assertNotIn("dealer_agent", html_nda)
            self.assertIn("wallpad_mcp_server", md)
            self.assertIn("<svg", svg)

    def test_merge_mined_two_machines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            r1 = Path(tmp) / "home"
            r2 = Path(tmp) / "work"
            r1.mkdir()
            r2.mkdir()
            self._create_sample_workspace(r1)
            extra = r2 / "work-hook-repo"
            (extra / "hooks").mkdir(parents=True)
            (extra / "hooks" / "guard.py").write_text("def check(dry_run=True): pass\n", encoding="utf-8")

            m1 = mine_all([r1], include_home=False, machine_label="home-mac")
            m2 = mine_all([r2], include_home=False, machine_label="work-mac")
            merged = merge_mined([m1, m2])
            self.assertEqual(len(merged["machines"]), 2)
            self.assertEqual(len(merged["candidates"]), 5)


if __name__ == "__main__":
    unittest.main()
