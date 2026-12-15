"""CLI entrypoint for agent-doctor v5.0 (mine, build, scan, prescribe, merge)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .merger import merge_mined
from .miner import mine_all
from .nda import anonymize_audit, build_opt_in_submission, verify_nda_clean
from .prescriber import prescribe_audit, render_prescriptions_md
from .renderer import render_dashboard_html, render_report_md, render_share_card_svg
from .scorer import load_benchmarks, score_and_aggregate


def _write_outputs(audit: dict[str, Any], out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    nda_payload, forbidden = anonymize_audit(audit)
    leaks = verify_nda_clean(nda_payload, forbidden)
    if leaks:
        raise RuntimeError(f"NDA leak detected before writing outputs: {leaks}")

    opt_in = build_opt_in_submission(nda_payload, forbidden)
    paths = {
        "audit": out_dir / "audit.json",
        "audit_nda": out_dir / "audit-nda.json",
        "opt_in": out_dir / "opt-in-submission.json",
        "dashboard": out_dir / "dashboard.html",
        "dashboard_nda": out_dir / "dashboard-nda.html",
        "report_md": out_dir / "report.md",
        "share_card": out_dir / "share-card.svg",
    }
    paths["audit"].write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    paths["audit_nda"].write_text(json.dumps(nda_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    paths["opt_in"].write_text(json.dumps(opt_in, ensure_ascii=False, indent=2), encoding="utf-8")
    paths["dashboard"].write_text(render_dashboard_html(audit, is_nda=False), encoding="utf-8")
    paths["dashboard_nda"].write_text(render_dashboard_html(nda_payload, is_nda=True), encoding="utf-8")
    paths["report_md"].write_text(render_report_md(audit), encoding="utf-8")
    paths["share_card"].write_text(render_share_card_svg(nda_payload), encoding="utf-8")
    return paths


def _load_verdicts(path: str | None) -> dict[str, dict[str, Any]] | None:
    if not path:
        return None
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return {item["candidate_id"]: item for item in raw if "candidate_id" in item}
    if isinstance(raw, dict):
        if "verdicts" in raw and isinstance(raw["verdicts"], list):
            return {item["candidate_id"]: item for item in raw["verdicts"] if "candidate_id" in item}
        return raw
    return None


def cmd_mine(args: argparse.Namespace) -> int:
    roots = [Path(r) for r in args.root]
    mined = mine_all(roots=roots, include_home=not args.no_home, machine_label=args.machine)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(mined, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[agent-doctor] 채굴 완료: {mined['repos_scanned_count']}개 레포에서 {len(mined['candidates'])}개 에이전트 후보 추출 → {out_path}")
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    mined_list = [json.loads(Path(f).read_text(encoding="utf-8")) for f in args.candidates]
    combined = merge_mined(mined_list) if len(mined_list) > 1 else mined_list[0]
    verdicts = _load_verdicts(args.verdicts)
    bench = load_benchmarks(Path(args.benchmarks) if args.benchmarks else None)
    audit = score_and_aggregate(combined, verdicts=verdicts, benchmarks=bench)
    paths = _write_outputs(audit, Path(args.out))
    s = audit["summary"]
    rel = s["relative"]
    print(
        f"[agent-doctor] 진단 완료: 실전 에이전트 {s['live_agents_count']}개 "
        f"(데몬 {s['daemon_agents_count']} · 루프 {s['loop_agents_count']} · 서브 {s['active_subagents_count']}) "
        f"| 정리 후보 초안 {s['archived_drafts_count']}개 | 인프라 {s['supporting_infra_count']}개"
    )
    print(f"[agent-doctor] 종합 절대점수: {s['overall_score']}/100 (Tier {s['overall_tier']}) | 전체 상위 {rel['overall_top_percent']}% | 주력 유형({s['primary_archetype_label']}) 상위 {rel['archetype_top_percent']}%")
    print(f"[agent-doctor] 생성 완료: {paths['dashboard']} / NDA: {paths['dashboard_nda']}")
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    """One-shot offline scan (mine + build without external verdict step)."""
    roots = [Path(r) for r in args.root]
    mined = mine_all(roots=roots, include_home=not args.no_home, machine_label=args.machine)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "candidates.json").write_text(json.dumps(mined, ensure_ascii=False, indent=2), encoding="utf-8")
    verdicts = _load_verdicts(args.verdicts)
    bench = load_benchmarks(Path(args.benchmarks) if args.benchmarks else None)
    audit = score_and_aggregate(mined, verdicts=verdicts, benchmarks=bench)
    paths = _write_outputs(audit, out_dir)
    s = audit["summary"]
    print(f"[agent-doctor] 스캔 완료: {s['repos_with_agents_count']}개 프로젝트 내 {s['total_agents_count']}개 개별 에이전트 | 종합 {s['overall_score']}/100 (Tier {s['overall_tier']})")
    print(f"[agent-doctor] 생성 완료: {paths['dashboard']} / NDA: {paths['dashboard_nda']}")
    return 0


def cmd_prescribe(args: argparse.Namespace) -> int:
    """Generate repair prescriptions from an existing audit.json."""
    target = Path(args.target)
    audit_path = target / "audit.json" if target.is_dir() else target
    if not target.exists() or not audit_path.is_file():
        print(f"[agent-doctor] 오류: audit.json 파일을 찾을 수 없습니다: {audit_path}", file=sys.stderr)
        return 2
    try:
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"[agent-doctor] 오류: audit.json을 읽을 수 없습니다 ({audit_path}): {exc}", file=sys.stderr)
        return 2
    if not isinstance(audit, dict):
        print(f"[agent-doctor] 오류: audit.json 최상위 값은 객체여야 합니다: {audit_path}", file=sys.stderr)
        return 2
    live_agents = audit.get("live_agents")
    summary = audit.get("summary")
    if not isinstance(live_agents, list) or not isinstance(summary, dict):
        print(f"[agent-doctor] 오류: 유효한 audit.json이 아닙니다 (live_agents 배열과 summary 객체가 필요합니다): {audit_path}", file=sys.stderr)
        return 2
    if any(not isinstance(agent, dict) for agent in live_agents):
        print(f"[agent-doctor] 오류: audit.json의 live_agents 항목은 모두 객체여야 합니다: {audit_path}", file=sys.stderr)
        return 2
    for agent in live_agents:
        score = agent.get("score")
        if score is not None and not isinstance(score, dict):
            print(f"[agent-doctor] 오류: audit.json의 각 score는 객체여야 합니다: {audit_path}", file=sys.stderr)
            return 2
        if isinstance(score, dict):
            checks = score.get("checks", [])
            if not isinstance(checks, list) or any(not isinstance(check, dict) for check in checks):
                print(f"[agent-doctor] 오류: audit.json의 score.checks는 객체 배열이어야 합니다: {audit_path}", file=sys.stderr)
                return 2
    if args.top is not None and args.top <= 0:
        print("[agent-doctor] 오류: --top은 1 이상의 정수여야 합니다.", file=sys.stderr)
        return 2

    report = prescribe_audit(
        audit,
        include_warn=args.include_warn,
        agent_filter=args.agent,
        top_n=args.top,
    )
    markdown = render_prescriptions_md(report)
    if args.out:
        out_path = Path(args.out)
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            if out_path.suffix.lower() == ".json":
                out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            else:
                out_path.write_text(markdown, encoding="utf-8")
        except OSError as exc:
            print(f"[agent-doctor] 오류: 처방 결과를 저장할 수 없습니다 ({out_path}): {exc}", file=sys.stderr)
            return 2

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        summary = report["summary"]
        print(
            f"[agent-doctor] 처방 완료: 에이전트 {summary['agents_evaluated']}개 · "
            f"수리 필요 {summary['agents_needing_fixes']}개 · 처방 {summary['total_prescriptions']}개"
        )
        print(markdown, end="")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="agent-doctor", description="v5.0 Hybrid deterministic+agent auditor with individual agent prescriptions.")
    sub = p.add_subparsers(dest="command", required=True)

    mn = sub.add_parser("mine", help="Stage 1: Exhaustively mine individual agent candidates to candidates.json.")
    mn.add_argument("--root", action="append", required=True, help="Root directory containing repositories.")
    mn.add_argument("--out", default="./candidates.json", help="Output candidates.json path.")
    mn.add_argument("--machine", default=None, help="Machine label.")
    mn.add_argument("--no-home", action="store_true", help="Skip scanning home agent ecosystems.")
    mn.set_defaults(func=cmd_mine)

    bd = sub.add_parser("build", help="Stage 3: Merge candidates, apply verdicts.json, score individually, and render dashboards.")
    bd.add_argument("candidates", nargs="+", help="One or more candidates.json files (e.g. home + work).")
    bd.add_argument("--verdicts", default=None, help="Optional Stage 2 verdicts.json from judge agent.")
    bd.add_argument("--out", default="./agent-doctor-out", help="Output directory.")
    bd.add_argument("--benchmarks", default=None, help="Optional custom benchmarks.json.")
    bd.set_defaults(func=cmd_build)

    sc = sub.add_parser("scan", help="One-shot scan (mine + build).")
    sc.add_argument("--root", action="append", required=True, help="Root directory containing repositories.")
    sc.add_argument("--out", default="./agent-doctor-out", help="Output directory.")
    sc.add_argument("--machine", default=None, help="Machine label.")
    sc.add_argument("--no-home", action="store_true", help="Skip home ecosystems.")
    sc.add_argument("--verdicts", default=None, help="Optional verdicts.json.")
    sc.add_argument("--benchmarks", default=None, help="Optional custom benchmarks.json.")
    sc.set_defaults(func=cmd_scan)

    pr = sub.add_parser("prescribe", help="Generate repair prescriptions from audit.json.")
    pr.add_argument("target", help="audit.json file or directory containing audit.json.")
    pr.add_argument("--agent", default=None, help="Filter by agent name, candidate ID, repository, or path.")
    pr.add_argument("--include-warn", action="store_true", help="Include WARN checks as partial recovery opportunities.")
    pr.add_argument("--top", type=int, default=None, help="Show at most N agents, ordered by recoverable points.")
    pr.add_argument("--out", default=None, help="Optional output file (.json for JSON, otherwise Markdown).")
    pr.add_argument("--json", action="store_true", help="Print the prescription report as JSON.")
    pr.set_defaults(func=cmd_prescribe)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
