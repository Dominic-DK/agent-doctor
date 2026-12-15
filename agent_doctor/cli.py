"""CLI entrypoint for agent-doctor (scan, merge, verify-nda)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .analyzer import analyze_discovery
from .discover import discover_all
from .merger import merge_audits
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


def cmd_scan(args: argparse.Namespace) -> int:
    roots = [Path(r) for r in args.root]
    discovery = discover_all(roots=roots, include_home=not args.no_home, machine_label=args.machine)
    analyzed = analyze_discovery(discovery)
    bench = load_benchmarks(Path(args.benchmarks) if args.benchmarks else None)
    audit = score_and_aggregate(analyzed, bench)
    paths = _write_outputs(audit, Path(args.out))

    s = audit["summary"]
    rel = s["relative"]
    print(f"[agent-doctor] 스캔 완료: {s['total_repos_scanned']}개 레포 중 {s['agent_projects_count']}개 에이전트 식별")
    print(f"[agent-doctor] 종합 절대점수: {s['overall_score']}/100 (Tier {s['overall_tier']}) | 전체 상위 {rel['overall_top_percent']}% | 주력 유형({s['primary_archetype_label']}) 상위 {rel['archetype_top_percent']}%")
    print(f"[agent-doctor] 생성 완료: {paths['dashboard']} / NDA: {paths['dashboard_nda']}")
    return 0


def cmd_merge(args: argparse.Namespace) -> int:
    audits: list[dict[str, Any]] = []
    for f in args.files:
        audits.append(json.loads(Path(f).read_text(encoding="utf-8")))
    merged = merge_audits(audits)
    paths = _write_outputs(merged, Path(args.out))
    s = merged["summary"]
    print(f"[agent-doctor] 병합 완료 ({len(audits)}개 머신): {s['agent_projects_count']}개 에이전트 | 종합 {s['overall_score']}/100 (Tier {s['overall_tier']})")
    print(f"[agent-doctor] 생성 완료: {paths['dashboard']} / NDA: {paths['dashboard_nda']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="agent-doctor", description="Deterministic auditor for local & multi-channel AI agents.")
    sub = p.add_subparsers(dest="command", required=True)

    sc = sub.add_parser("scan", help="Scan root directories and local agent ecosystem.")
    sc.add_argument("--root", action="append", required=True, help="Root directory containing repositories (repeatable).")
    sc.add_argument("--out", default="./agent-doctor-out", help="Output directory.")
    sc.add_argument("--machine", default=None, help="Machine label (e.g. home-macbook, work-macbook).")
    sc.add_argument("--no-home", action="store_true", help="Skip scanning ~/.claude, ~/.agents, ~/.gemini, ~/.codex.")
    sc.add_argument("--benchmarks", default=None, help="Optional custom benchmarks.json path.")
    sc.set_defaults(func=cmd_scan)

    mg = sub.add_parser("merge", help="Merge multiple machine audit.json files into one bottom-up report.")
    mg.add_argument("files", nargs="+", help="Paths to audit.json files from each machine.")
    mg.add_argument("--out", default="./agent-doctor-merged", help="Output directory.")
    mg.set_defaults(func=cmd_merge)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
