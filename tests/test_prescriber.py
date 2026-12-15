"""Tests for prescription scoring and the prescribe CLI."""

from __future__ import annotations

import contextlib
import io
import json
import plistlib
import tempfile
import unittest
from pathlib import Path

from agent_doctor.cli import main
from agent_doctor.miner import mine_all, mine_daemons
from agent_doctor.prescriber import prescribe_agent, prescribe_audit
from agent_doctor.scorer import score_and_aggregate


class PrescriberTest(unittest.TestCase):
    @staticmethod
    def _agent(kind: str, *, total: float = 40.0) -> dict:
        checks = {
            "daemon-agent": [
                {"id": "io_contract", "label": "I/O", "weight": 12, "status": "WARN", "detail": "schema"},
                {"id": "verification", "label": "Verify", "weight": 8, "status": "FAIL", "detail": "dry-run"},
                {"id": "bounds_budget", "label": "Bounds", "weight": 8, "status": "FAIL"},
                {"id": "sandbox_isolation", "label": "Sandbox", "weight": 6, "status": "N/A"},
                {"id": "secret_hygiene", "label": "Secrets", "weight": 6, "status": "PASS"},
            ],
            "loop-agent": [
                {"id": "schema_contract", "label": "Schema", "weight": 12, "status": "FAIL"},
                {"id": "unit_test", "label": "Test", "weight": 8, "status": "FAIL"},
                {"id": "execution_bounds", "label": "Bounds", "weight": 8, "status": "WARN"},
                {"id": "safety_guardrails", "label": "Safety", "weight": 6, "status": "N/A"},
            ],
            "active-subagent": [
                {"id": "io_contract", "label": "I/O", "weight": 12, "status": "FAIL"},
                {"id": "unit_test", "label": "Test", "weight": 8, "status": "WARN"},
                {"id": "bounds_rules", "label": "Rules", "weight": 10, "status": "FAIL"},
                {"id": "model_tools", "label": "Tools", "weight": 10, "status": "N/A"},
            ],
        }[kind]
        return {
            "candidate_id": kind,
            "agent_name": kind,
            "repo_name": "sample",
            "rel_path": f"agents/{kind}",
            "kind": kind,
            "score": {"total": total, "tier": "D", "checks": checks},
        }

    def test_defect_prescriptions_use_applicable_axis_weight(self) -> None:
        markers = {"daemon-agent": "--budget", "loop-agent": "TypedDict", "active-subagent": "##"}
        axis_ids = {
            "daemon-agent": {"contract_determinism": {"io_contract", "verification"}, "control_safety": {"bounds_budget", "sandbox_isolation", "secret_hygiene"}},
            "loop-agent": {"contract_determinism": {"schema_contract", "unit_test"}, "control_safety": {"execution_bounds", "safety_guardrails"}},
            "active-subagent": {"contract_determinism": {"io_contract"}, "harness_modularity": {"unit_test"}, "control_safety": {"bounds_rules", "model_tools"}},
        }
        for kind, marker in markers.items():
            with self.subTest(kind=kind):
                agent = self._agent(kind)
                result = prescribe_agent(agent)
                self.assertTrue(result["prescriptions"])
                self.assertTrue(all(item["status"] == "FAIL" for item in result["prescriptions"]))
                self.assertTrue(all(item["repair_prompt"] for item in result["prescriptions"]))
                self.assertTrue(any(marker in item["patch_snippet"] for item in result["prescriptions"]))
                for item in result["prescriptions"]:
                    check = next(c for c in agent["score"]["checks"] if c["id"] == item["check_id"])
                    denominator = sum(
                        c["weight"] for c in agent["score"]["checks"]
                        if c["id"] in axis_ids[kind][item["axis"]] and c["status"] != "N/A"
                    )
                    self.assertEqual(item["estimated_gain_points"], round(check["weight"] / denominator * 20, 1))
                    self.assertLessEqual(result["projected_score"], 100.0)
                self.assertLess(result["projected_score"], 100.0)
                self.assertGreater(result["projected_score"], result["current_score"])

    def test_warn_is_half_weight_and_top_uses_recovery_order(self) -> None:
        audit = {"live_agents": [self._agent(k) for k in ("daemon-agent", "loop-agent", "active-subagent")], "summary": {}}
        fails_only = prescribe_audit(audit)
        with_warn = prescribe_audit(audit, include_warn=True)
        self.assertGreater(with_warn["summary"]["total_prescriptions"], fails_only["summary"]["total_prescriptions"])
        loop = prescribe_agent(self._agent("loop-agent"), include_warn=True)
        warn = next(item for item in loop["prescriptions"] if item["status"] == "WARN")
        self.assertEqual(warn["estimated_gain_points"], 10.0)
        filtered = prescribe_audit(audit, agent_filter="LOOP", include_warn=True)
        self.assertEqual([a["agent_name"] for a in filtered["agent_prescriptions"]], ["loop-agent"])
        ranked = with_warn["agent_prescriptions"]
        self.assertEqual(ranked[0]["kind"], "active-subagent")
        self.assertEqual(prescribe_audit(audit, include_warn=True, top_n=1)["agent_prescriptions"], ranked[:1])

    def test_projected_score_is_capped_at_100(self) -> None:
        agent = self._agent("loop-agent", total=99.8)
        self.assertEqual(prescribe_agent(agent)["projected_score"], 100.0)

    def test_empty_unknown_checks_and_repo_docs_axis_fallbacks(self) -> None:
        self.assertEqual(prescribe_audit({})["summary"]["agents_evaluated"], 0)
        unknown = self._agent("loop-agent")
        unknown["score"]["checks"] = [{"id": "future_check", "status": "FAIL", "weight": 10, "label": "Future"}]
        unknown_result = prescribe_agent(unknown)
        self.assertEqual(unknown_result["prescriptions"][0]["estimated_gain_points"], 0.0)
        self.assertIn("Future", unknown_result["prescriptions"][0]["repair_prompt"])

        loop = self._agent("loop-agent")
        loop["score"]["checks"] = [{"id": "repo_docs", "status": "FAIL", "weight": 8}]
        subagent = self._agent("active-subagent")
        subagent["score"]["checks"] = [{"id": "repo_docs", "status": "FAIL", "weight": 8}]
        self.assertEqual(prescribe_agent(loop)["prescriptions"][0]["axis"], "harness_modularity")
        self.assertEqual(prescribe_agent(subagent)["prescriptions"][0]["axis"], "observability_recovery")

    @staticmethod
    def _workspace(root: Path) -> None:
        repo = root / "repo"
        (repo / ".codex" / "agents").mkdir(parents=True)
        (repo / "src").mkdir()
        (repo / "tests").mkdir()
        (repo / "README.md").write_text("# Example agent\n", encoding="utf-8")
        (repo / "src" / "dealer_agent.py").write_text(
            "import logging\nimport openai\nclass Out: pass\ndef run(max_steps=5, timeout=30):\n    while max_steps > 0:\n        return Out()\n", encoding="utf-8"
        )
        (repo / ".codex" / "agents" / "active-reviewer.toml").write_text(
            'name = "active-reviewer"\ndescription = "Reviews code changes and reports issues."\ninstructions = "Review the supplied code."\n', encoding="utf-8"
        )
        (repo / "tests" / "test_loop_agent.py").write_text("def test_agent(): pass\n", encoding="utf-8")
        launch_agents = root / "home" / "Library" / "LaunchAgents"
        launch_agents.mkdir(parents=True)
        with (launch_agents / "com.example.daemon-agent.plist").open("wb") as fh:
            plistlib.dump({"Label": "com.example.daemon-agent", "ProgramArguments": ["/usr/bin/python3", "/tmp/agent.py", "--engine", "claude"], "StartCalendarInterval": {"Hour": 7}}, fh)

    def test_cli_real_mine_score_and_file_directory_json_out(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self._workspace(base)
            mined = mine_all([base], include_home=False, machine_label="test")
            mined["candidates"].extend(mine_daemons(home_dir=base / "home", machine_label="test"))
            for candidate in mined["candidates"]:
                if candidate["agent_name"] == "active-reviewer":
                    candidate["spawn_count"] = 5
            audit = score_and_aggregate(mined)
            self.assertEqual({a["kind"] for a in audit["live_agents"]}, {"daemon-agent", "loop-agent", "active-subagent"})
            audit_file = base / "audit.json"
            audit_file.write_text(json.dumps(audit), encoding="utf-8")

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                self.assertEqual(main(["prescribe", str(base), "--agent", "dealer_agent", "--json"]), 0)
            payload = json.loads(stdout.getvalue())
            self.assertEqual(payload["summary"]["agents_evaluated"], 1)
            self.assertEqual(payload["agent_prescriptions"][0]["kind"], "loop-agent")

            json_out = base / "nested" / "prescriptions.json"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                self.assertEqual(main(["prescribe", str(audit_file), "--include-warn", "--top", "2", "--out", str(json_out), "--json"]), 0)
            saved = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(saved["summary"]["agents_evaluated"], 2)
            self.assertEqual(json.loads(stdout.getvalue()), saved)

            md_out = base / "prescriptions.md"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                self.assertEqual(main(["prescribe", str(audit_file), "--out", str(md_out)]), 0)
            self.assertIn("# 에이전트 수리 처방 리포트", md_out.read_text(encoding="utf-8"))
            self.assertIn("처방 완료", stdout.getvalue())

    def test_cli_rejects_missing_corrupt_and_invalid_audits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cases = {
                "missing directory": (base / "empty", None),
                "corrupt JSON": (base / "corrupt.json", "{"),
                "top-level array": (base / "array.json", "[]"),
                "candidates file": (base / "candidates.json", '{"candidates": []}'),
                "null agents": (base / "null.json", '{"live_agents": null, "summary": {}}'),
                "non-object agent": (base / "item.json", '{"live_agents": [123], "summary": {}}'),
                "non-object summary": (base / "summary.json", '{"live_agents": [], "summary": []}'),
            }
            (base / "empty").mkdir()
            for label, (path, payload) in cases.items():
                with self.subTest(case=label):
                    if payload is not None:
                        path.write_text(payload, encoding="utf-8")
                    stderr = io.StringIO()
                    with contextlib.redirect_stderr(stderr):
                        code = main(["prescribe", str(path)])
                    self.assertEqual(code, 2)
                    self.assertIn("오류", stderr.getvalue())

    def test_cli_rejects_nonpositive_top_and_directory_out(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            audit = base / "audit.json"
            audit.write_text('{"live_agents": [], "summary": {}}', encoding="utf-8")
            for top in ("0", "-1"):
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    self.assertEqual(main(["prescribe", str(audit), "--top", top]), 2)
                self.assertIn("--top", stderr.getvalue())
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                self.assertEqual(main(["prescribe", str(audit), "--out", str(base)]), 2)
            self.assertIn("저장할 수 없습니다", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
