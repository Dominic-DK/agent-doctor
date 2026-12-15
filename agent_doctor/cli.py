"""CLI entrypoint for agent-doctor v4.0 (mine, build, scan, merge)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .merger import merge_mined
from .miner import mine_all
from .nda import anonymize_audit, build_opt_in_submission, verify_nda_clean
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


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="agent-doctor", description="v4.0 Hybrid deterministic+agent auditor at individual agent granularity.")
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

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
