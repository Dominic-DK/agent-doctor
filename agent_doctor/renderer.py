"""Render v5.0 3-bucket architecture-visualized HTML dashboards (Full + NDA), Markdown report, and SVG share card."""

from __future__ import annotations

import html
import json
import math
from typing import Any

AXIS_LABELS: list[tuple[str, str]] = [
    ("contract_determinism", "입출력 계약"),
    ("control_safety", "상한·권한·안전"),
    ("observability_recovery", "관측·복구"),
    ("harness_modularity", "아키텍처 완성도"),
    ("maturity_usage", "실전 가동·사용"),
]

KIND_PALETTE: dict[str, tuple[str, str]] = {
    "daemon-agent": ("#e11d48", "#fda4af"),
    "loop-agent": ("#2563eb", "#93c5fd"),
    "active-subagent": ("#059669", "#6ee7b7"),
    "mcp-server": ("#7c3aed", "#c4b5fd"),
    "hook-mod": ("#d97706", "#fcd34d"),
}


def _bot_avatar_svg(name: str, kind: str, tier: str, status: str, size: int = 34) -> str:
    h = 2166136261
    for ch in f"{name}:{kind}":
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    body, accent = KIND_PALETTE.get(kind, ("#334155", "#94a3b8"))
    rects: list[str] = []
    if kind == "daemon-agent":
        rects.append(f'<rect x="2" y="0" width="1" height="1" fill="{accent}"/><rect x="5" y="0" width="1" height="1" fill="{accent}"/>')
        rects.append(f'<rect x="3" y="1" width="2" height="1" fill="{body}"/>')
    elif kind == "loop-agent":
        rects.append(f'<rect x="3" y="0" width="2" height="1" fill="{accent}"/><rect x="3.5" y="1" width="1" height="1" fill="{body}"/>')
    elif kind == "active-subagent":
        rects.append(f'<rect x="2" y="0" width="1" height="1" fill="{accent}"/><rect x="3.5" y="0" width="1" height="1" fill="{accent}"/><rect x="5" y="0" width="1" height="1" fill="{accent}"/><rect x="2" y="1" width="4" height="1" fill="{accent}"/>')
    else:
        rects.append(f'<rect x="1" y="1" width="1" height="2" fill="{accent}"/><rect x="6" y="1" width="1" height="2" fill="{accent}"/>')

    for r in range(2, 7):
        for c in range(1, 4):
            bit = (h >> ((r - 2) * 3 + (c - 1))) & 1
            if bit or (r in (3, 4, 5) and c in (2, 3)):
                rects.append(f'<rect x="{c}" y="{r}" width="1" height="1" fill="{body}"/><rect x="{7 - c}" y="{r}" width="1" height="1" fill="{body}"/>')

    rects.append(f'<rect x="2" y="7" width="1" height="1" fill="{accent}"/><rect x="5" y="7" width="1" height="1" fill="{accent}"/>')
    if status in ("Dormant", "Disabled"):
        rects.append('<rect x="2" y="4" width="1.2" height="0.45" fill="#ffffff"/><rect x="4.8" y="4" width="1.2" height="0.45" fill="#ffffff"/><text x="6.4" y="2.2" font-size="2.1" font-weight="800" fill="#94a3b8">z</text>')
    elif tier in ("S", "A") or status == "Running":
        rects.append('<rect x="2.1" y="3.5" width="1.1" height="1.1" rx="0.2" fill="#ffffff"/><rect x="4.8" y="3.5" width="1.1" height="1.1" rx="0.2" fill="#ffffff"/><rect x="3" y="5.3" width="2" height="0.5" rx="0.2" fill="#ffffff"/>')
    else:
        rects.append('<rect x="2.2" y="3.6" width="1" height="1" fill="#ffffff"/><rect x="4.8" y="3.6" width="1" height="1" fill="#ffffff"/><rect x="3.2" y="5.4" width="1.6" height="0.45" fill="#ffffff"/>')
    return f'<svg viewBox="0 0 8 8" width="{size}" height="{size}" shape-rendering="crispEdges" aria-hidden="true">{"".join(rects)}</svg>'


def _radar_svg(axes: dict[str, float]) -> str:
    cx, cy, r = 148, 132, 84
    n = len(AXIS_LABELS)
    grid_lines = [
        f'<polygon points="{" ".join(f"{cx + r * ring * math.cos(-math.pi / 2 + 2 * math.pi * i / n):.1f},{cy + r * ring * math.sin(-math.pi / 2 + 2 * math.pi * i / n):.1f}" for i in range(n))}" fill="none" class="radar-grid" stroke-width="1"/>'
        for ring in (0.25, 0.5, 0.75, 1.0)
    ]
    spokes, labels, data_pts = [], [], []
    for i, (key, label) in enumerate(AXIS_LABELS):
        ang = -math.pi / 2 + 2 * math.pi * i / n
        spokes.append(f'<line x1="{cx}" y1="{cy}" x2="{cx + r * math.cos(ang):.1f}" y2="{cy + r * math.sin(ang):.1f}" class="radar-grid" stroke-width="1"/>')
        val = axes.get(key, 0.0)
        labels.append(f'<text x="{cx + (r + 30) * math.cos(ang):.1f}" y="{cy + (r + 18) * math.sin(ang):.1f}" text-anchor="middle" class="radar-label" font-size="11.5" font-weight="600">{html.escape(label)} {val:.1f}</text>')
        ratio = max(0.0, min(1.0, val / 20.0))
        data_pts.append(f"{cx + r * ratio * math.cos(ang):.1f},{cy + r * ratio * math.sin(ang):.1f}")
    return (
        '<svg viewBox="-32 0 360 268" width="340" height="260" style="max-width:100%;height:auto;" role="img" aria-label="5-axis score radar">'
        + "".join(grid_lines) + "".join(spokes)
        + f'<polygon points="{" ".join(data_pts)}" class="radar-area" stroke-width="2.2"/>'
        + "".join(labels) + "</svg>"
    )


def _safe_json_for_script(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")


def render_dashboard_html(audit: dict[str, Any], is_nda: bool = False) -> str:
    s = audit["summary"]
    rel = s["relative"]
    axes = s["overall_axes"]
    best_ax = max(axes, key=axes.get) if axes else "contract_determinism"
    worst_ax = min(axes, key=axes.get) if axes else "maturity_usage"
    ax_map = dict(AXIS_LABELS)

    mode_badge = "NDA 익명 모드" if is_nda else "로컬 전체 모드"
    mode_class = "badge-nda" if is_nda else "badge-local"

    ui_live = [
        {
            "name": ag["agent_name"],
            "repo": ag["repo_name"],
            "path": "" if is_nda else ag.get("rel_path", ""),
            "kind": ag["kind"],
            "kind_label": ag["kind_label"],
            "arch": ag["archetype"],
            "arch_label": ag["archetype_label"],
            "role": ag.get("role_summary", ""),
            "status": ag.get("usage_status", "Active"),
            "spawns": int(ag.get("spawn_count", 0)),
            "lines": ag.get("lines", 0),
            "commits": ag.get("file_git", {}).get("commits", 0),
            "machine": ag.get("source_machine", ""),
            "anatomy": ag.get("anatomy", {}),
            "warnings": ag.get("doctor_warnings", []),
            "score": ag["score"]["total"],
            "tier": ag["score"]["tier"],
            "checks": ag["score"].get("checks", []),
        }
        for ag in audit.get("live_agents", audit.get("agents", []))
    ]
    ui_drafts = [
        {
            "name": d["agent_name"],
            "repo": d["repo_name"],
            "path": "" if is_nda else d.get("rel_path", ""),
            "kind": d["kind"],
            "reason": d.get("reason", ""),
            "spawns": int(d.get("spawn_count", 0)),
            "machine": d.get("source_machine", ""),
        }
        for d in audit.get("archived_drafts", [])
    ]
    ui_infra = [
        {
            "name": x["name"],
            "repo": x["repo_name"],
            "path": "" if is_nda else x.get("rel_path", ""),
            "kind": x["kind"],
            "kind_label": x.get("kind_label", x["kind"]),
            "role": x.get("role_summary", ""),
            "machine": x.get("source_machine", ""),
        }
        for x in audit.get("supporting_infra", [])
    ]

    embedded = _safe_json_for_script(
        {
            "live": ui_live,
            "drafts": ui_drafts,
            "infra": ui_infra,
            "archetypes": s.get("archetypes", []),
            "machines": s.get("machines", []),
            "is_nda": is_nda,
        }
    )

    opt_in_payload = html.escape(
        json.dumps(
            {
                "overall_score": s["overall_score"],
                "overall_tier": s["overall_tier"],
                "primary_archetype": s["primary_archetype"],
                "live_agents_count": s["live_agents_count"],
                "daemon_agents_count": s["daemon_agents_count"],
                "loop_agents_count": s["loop_agents_count"],
                "active_subagents_count": s["active_subagents_count"],
                "overall_axes": s["overall_axes"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )

    return f"""<!doctype html>
<html lang="ko" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>agent-doctor v5.0 — 실전 에이전트 심층 진단 콘솔</title>
<style>
  :root {{
    --bg: #f6f8fa; --surface: #ffffff; --sub: #f1f5f9; --border: #e2e8f0; --border-strong: #cbd5e1;
    --text: #0f172a; --muted: #475569; --subtle: #64748b; --accent: #1d4ed8; --accent-soft: #eff6ff;
    --pass: #059669; --pass-bg: #ecfdf5; --warn: #b45309; --warn-bg: #fffbeb; --fail: #dc2626; --fail-bg: #fef2f2;
    --rose: #e11d48; --rose-bg: #fff1f2;
    --radar-grid: #cbd5e1; --radar-area: rgba(29,78,216,0.18); --radar-stroke: #1d4ed8;
    --shadow: 0 1px 2px rgba(15,23,42,0.05);
  }}
  [data-theme="dark"] {{
    --bg: #0b1120; --surface: #111827; --sub: #1e293b; --border: #1f2937; --border-strong: #334155;
    --text: #f1f5f9; --muted: #94a3b8; --subtle: #64748b; --accent: #38bdf8; --accent-soft: rgba(56,189,248,0.12);
    --pass: #34d399; --pass-bg: rgba(16,185,129,0.14); --warn: #fbbf24; --warn-bg: rgba(245,158,11,0.14); --fail: #f87171; --fail-bg: rgba(239,68,68,0.14);
    --rose: #fb7185; --rose-bg: rgba(225,29,72,0.15);
    --radar-grid: #334155; --radar-area: rgba(56,189,248,0.24); --radar-stroke: #38bdf8; --shadow: none;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Pretendard", "Segoe UI", sans-serif;
    background: var(--bg); color: var(--text); font-size: 14.5px; line-height: 1.55; font-variant-numeric: tabular-nums;
  }}
  .wrap {{ max-width: 1160px; margin: 0 auto; padding: 24px 20px 72px; }}
  .topbar {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; padding-bottom: 16px; border-bottom: 1px solid var(--border); margin-bottom: 20px; }}
  .brand {{ display: flex; align-items: baseline; gap: 10px; }}
  .brand h1 {{ margin: 0; font-size: 1.45rem; font-weight: 800; letter-spacing: -0.025em; }}
  .brand-meta {{ color: var(--muted); font-size: 0.85rem; }}
  .top-actions {{ display: flex; align-items: center; gap: 8px; }}
  .badge-local {{ background: var(--accent-soft); color: var(--accent); border: 1px solid var(--border-strong); padding: 5px 11px; border-radius: 999px; font-size: 0.8rem; font-weight: 600; }}
  .badge-nda {{ background: var(--pass-bg); color: var(--pass); border: 1px solid var(--pass); padding: 5px 11px; border-radius: 999px; font-size: 0.8rem; font-weight: 600; }}
  .btn-ghost {{ background: var(--surface); color: var(--text); border: 1px solid var(--border-strong); padding: 6px 12px; border-radius: 8px; font-size: 0.82rem; font-weight: 600; cursor: pointer; }}
  .btn-ghost:hover {{ background: var(--sub); }}

  .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 20px 22px; box-shadow: var(--shadow); margin-bottom: 18px; }}
  .exec-grid {{ display: grid; grid-template-columns: 1.35fr 1fr; gap: 18px; margin-bottom: 18px; }}
  @media (max-width: 840px) {{ .exec-grid {{ grid-template-columns: 1fr; }} }}

  .score-row {{ display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }}
  .score-num {{ font-size: 3.1rem; font-weight: 800; letter-spacing: -0.03em; color: var(--accent); line-height: 1; }}
  .score-denom {{ font-size: 1.05rem; color: var(--muted); font-weight: 600; }}
  .tier-pill {{
    display: inline-flex; align-items: center; justify-content: center;
    width: auto; height: auto; padding: 5px 12px; border-radius: 999px;
    font-weight: 800; font-size: 0.86rem; white-space: nowrap; line-height: 1.2;
  }}
  .tier {{ display: inline-flex; align-items: center; justify-content: center; width: 26px; height: 26px; border-radius: 7px; font-weight: 800; font-size: 0.82rem; flex-shrink: 0; }}
  .tier-S {{ background: #1d4ed8; color: #fff; }}
  .tier-A {{ background: #059669; color: #fff; }}
  .tier-B {{ background: #d97706; color: #fff; }}
  .tier-C {{ background: #dc2626; color: #fff; }}
  .tier-D {{ background: #64748b; color: #fff; }}

  .insight-line {{ margin: 14px 0 16px; padding: 11px 14px; background: var(--sub); border-left: 3px solid var(--accent); border-radius: 0 8px 8px 0; font-size: 0.9rem; }}
  .kpi-strip {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(125px, 1fr)); gap: 10px; }}
  .kpi {{ background: var(--sub); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; }}
  .kpi small {{ display: block; color: var(--muted); font-size: 0.78rem; }}
  .kpi strong {{ font-size: 1.15rem; }}
  .kpi-muted strong {{ color: var(--muted); }}

  .radar-box {{ display: flex; align-items: center; justify-content: center; }}
  .radar-grid {{ stroke: var(--radar-grid); }}
  .radar-area {{ fill: var(--radar-area); stroke: var(--radar-stroke); }}
  .radar-label {{ fill: var(--text); }}

  h2 {{ margin: 0 0 12px; font-size: 1.05rem; font-weight: 700; }}
  h3.sec-title {{ margin: 18px 0 10px; font-size: 0.96rem; font-weight: 800; display: flex; align-items: center; gap: 8px; }}
  h3.sec-title:first-child {{ margin-top: 0; }}

  /* Roster Gallery */
  .roster-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(118px, 1fr)); gap: 10px; }}
  .bot-tile {{
    background: var(--sub); border: 1px solid var(--border); border-radius: 12px;
    padding: 10px 8px; text-align: center; cursor: pointer; transition: transform .12s, border-color .12s;
  }}
  .bot-tile:hover {{ transform: translateY(-2px); border-color: var(--accent); background: var(--surface); }}
  .bot-tile-name {{ font-size: 0.78rem; font-weight: 700; margin-top: 5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .bot-tile-sub {{ font-size: 0.72rem; color: var(--muted); }}

  /* 4-Tab Workbench */
  .tabs {{ display: flex; flex-wrap: wrap; gap: 6px; border-bottom: 1px solid var(--border); padding-bottom: 12px; margin-bottom: 16px; }}
  .tab {{
    border: 1px solid var(--border); background: var(--sub); color: var(--muted);
    padding: 8px 14px; border-radius: 9px; font-weight: 700; font-size: 0.86rem; cursor: pointer;
  }}
  .tab.active {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
  .search-row {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 14px; }}
  .search-input {{ flex: 1; min-width: 220px; padding: 9px 13px; border-radius: 9px; border: 1px solid var(--border-strong); background: var(--surface); color: var(--text); font-size: 0.9rem; }}

  /* Agent Anatomy Card */
  .ag-card {{
    border: 1px solid var(--border); border-radius: 12px; background: var(--surface);
    padding: 14px 16px; margin-bottom: 10px;
  }}
  .ag-card.daemon-card {{ border-left: 4px solid var(--rose); }}
  .ag-card > summary {{ cursor: pointer; list-style: none; }}
  .ag-head {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }}
  .ag-id {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .ag-name {{ font-weight: 800; font-size: 0.98rem; }}
  .pill {{ background: var(--sub); border: 1px solid var(--border); color: var(--muted); padding: 2px 8px; border-radius: 6px; font-size: 0.78rem; font-weight: 600; }}
  .pill-run {{ background: var(--pass-bg); color: var(--pass); border-color: transparent; }}
  .pill-daemon {{ background: var(--rose-bg); color: var(--rose); border-color: transparent; }}
  .pill-spawn {{ background: var(--accent-soft); color: var(--accent); border-color: transparent; }}
  .ag-role {{ margin: 6px 0 8px; font-size: 0.9rem; color: var(--text); }}

  /* Pipeline Anatomy Flow Bar */
  .flow-bar {{
    display: flex; flex-wrap: wrap; align-items: center; gap: 6px;
    padding: 9px 12px; background: var(--sub); border-radius: 9px; font-size: 0.8rem; margin-bottom: 8px;
  }}
  .flow-node {{ background: var(--surface); border: 1px solid var(--border); padding: 3px 8px; border-radius: 6px; }}
  .flow-node b {{ color: var(--muted); font-weight: 700; margin-right: 4px; }}
  .flow-arrow {{ color: var(--subtle); font-weight: 700; }}

  /* Doctor Warnings Box */
  .warn-box {{
    background: var(--warn-bg); border: 1px solid rgba(180,83,9,0.25); color: var(--warn);
    border-radius: 8px; padding: 8px 12px; font-size: 0.82rem; margin-bottom: 6px;
  }}
  .warn-box ul {{ margin: 0; padding-left: 18px; }}

  .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.77rem; color: var(--subtle); }}
  .chk-list {{ margin: 10px 0 0; padding: 10px 0 0 18px; border-top: 1px solid var(--border); font-size: 0.84rem; }}
  .st-pass {{ color: var(--pass); font-weight: 700; margin-right: 6px; }}
  .st-warn {{ color: var(--warn); font-weight: 700; margin-right: 6px; }}
  .st-fail {{ color: var(--fail); font-weight: 700; margin-right: 6px; }}

  .acc {{ border: 1px solid var(--border); border-radius: 10px; margin-bottom: 8px; background: var(--surface); }}
  .acc > summary {{ cursor: pointer; list-style: none; padding: 11px 14px; font-weight: 700; display: flex; justify-content: space-between; }}
  .acc-body {{ padding: 0 14px 12px; }}

  table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; }}
  th, td {{ text-align: left; padding: 10px 8px; border-bottom: 1px solid var(--border); }}
  th {{ color: var(--muted); background: var(--sub); font-weight: 700; }}
  .bar-bg {{ height: 10px; background: var(--sub); border-radius: 999px; overflow: hidden; margin-top: 4px; }}
  .bar-fill {{ height: 100%; background: var(--accent); }}
  pre {{ background: var(--sub); padding: 14px; border-radius: 10px; overflow-x: auto; font-size: 0.82rem; border: 1px solid var(--border); }}
  .btn-primary {{ background: var(--accent); color: #fff; border: 0; padding: 8px 14px; border-radius: 8px; font-weight: 600; cursor: pointer; }}
  .muted {{ color: var(--muted); }}
</style>
</head>
<body>
<div class="wrap">
  <header class="topbar">
    <div class="brand">
      <h1>agent-doctor</h1>
      <span class="brand-meta">v5.0 심층 진단 · {html.escape(audit['scanned_at'][:10])}</span>
    </div>
    <div class="top-actions">
      <span class="{mode_class}">{mode_badge}</span>
      <button id="theme-toggle" class="btn-ghost" type="button">다크 모드</button>
    </div>
  </header>

  <!-- 1층: 3초 Executive Summary -->
  <section class="exec-grid">
    <div class="card" style="margin-bottom:0;">
      <div class="score-row">
        <span class="score-num">{s['overall_score']}</span>
        <span class="score-denom">/ 100</span>
        <span class="tier-{html.escape(s['overall_tier'])} tier-pill">Tier {html.escape(s['overall_tier'])}</span>
        <span class="muted" style="font-size:0.9rem;">전체 상위 <strong>{rel['overall_top_percent']}%</strong> · {html.escape(s['primary_archetype_label'])} 내 상위 <strong>{rel['archetype_top_percent']}%</strong></span>
      </div>
      <div class="insight-line">
        <strong>의사 소견:</strong> 실제 가동 중인 에이전트 <strong>{s['live_agents_count']}개</strong>만 정밀 채점했습니다
        (상시 데몬 {s['daemon_agents_count']} · 코드 루프 {s['loop_agents_count']} · 실전 서브에이전트 {s['active_subagents_count']}).
        가장 강한 축은 <strong>{html.escape(ax_map.get(best_ax, best_ax))} ({axes.get(best_ax, 0.0)}/20)</strong>,
        우선 보강할 축은 <strong>{html.escape(ax_map.get(worst_ax, worst_ax))} ({axes.get(worst_ax, 0.0)}/20)</strong>이며,
        처방 경고 <strong>{s['warnings_total']}건</strong>이 탐지되었습니다.
      </div>
      <div class="kpi-strip">
        <div class="kpi"><small>상시 · 스케줄 데몬</small><strong style="color:var(--rose);">{s['daemon_agents_count']}개</strong></div>
        <div class="kpi"><small>코드 루프 에이전트</small><strong style="color:var(--accent);">{s['loop_agents_count']}개</strong></div>
        <div class="kpi"><small>실전 서브에이전트</small><strong style="color:var(--pass);">{s['active_subagents_count']}개</strong></div>
        <div class="kpi kpi-muted"><small>정리 후보 (일회용)</small><strong>{s['archived_drafts_count']}개</strong></div>
        <div class="kpi kpi-muted"><small>MCP · 훅 인프라</small><strong>{s['supporting_infra_count']}개</strong></div>
      </div>
    </div>
    <div class="card radar-box" style="margin-bottom:0;">
      {_radar_svg(axes)}
    </div>
  </section>

  <!-- 2층: 실전 에이전트 군단 갤러리 -->
  <section class="card">
    <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;margin-bottom:12px;">
      <h2 style="margin:0;">실전 에이전트 군단 ({s['live_agents_count']}개 · 클릭 시 바로 이동)</h2>
      <span class="muted" style="font-size:0.8rem;">로즈: 상시 데몬 · 파랑: 코드 루프 · 초록: 실전 서브에이전트</span>
    </div>
    <div id="roster-grid" class="roster-grid"></div>
  </section>

  <!-- 3층: 4-탭 워크벤치 -->
  <section class="card">
    <div class="tabs" role="tablist">
      <button class="tab active" data-tab="live" type="button">실전 에이전트 ({s['live_agents_count']})</button>
      <button class="tab" data-tab="drafts" type="button">정리 후보 · 일회용 초안 ({s['archived_drafts_count']})</button>
      <button class="tab" data-tab="infra" type="button">하네스 · 도구 인프라 ({s['supporting_infra_count']})</button>
      <button class="tab" data-tab="compare" type="button">유형 · 장비별 비교</button>
    </div>

    <div class="search-row">
      <input id="search-input" class="search-input" type="search" placeholder="에이전트 이름, 엔진, MCP, 경고, 프로젝트로 검색...">
      <button id="clear-search" class="btn-ghost" type="button">초기화</button>
    </div>

    <div id="stage"></div>
  </section>

  <section class="card">
    <details>
      <summary style="cursor:pointer;font-weight:700;">익명 점수 공개하기 (Opt-in, 선택 사항)</summary>
      <p class="muted" style="font-size:0.86rem;margin:10px 0;">경로·레포명·코드가 전혀 없는 익명 숫자 요약만 복사해 리더보드에 제출할 수 있습니다.</p>
      <pre id="optin-json">{opt_in_payload}</pre>
      <button class="btn-primary" type="button" onclick="navigator.clipboard.writeText(document.getElementById('optin-json').textContent); this.textContent='복사 완료!';">익명 JSON 복사</button>
    </details>
  </section>
</div>

<script type="application/json" id="audit-data">{embedded}</script>
<script>
(() => {{
  const DATA = JSON.parse(document.getElementById('audit-data').textContent);
  const state = {{ tab: 'live', q: '' }};
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, m => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[m]));

  const KIND_COLORS = {{
    'daemon-agent': ['#e11d48', '#fda4af'],
    'loop-agent': ['#2563eb', '#93c5fd'],
    'active-subagent': ['#059669', '#6ee7b7'],
    'mcp-server': ['#7c3aed', '#c4b5fd'],
    'hook-mod': ['#d97706', '#fcd34d'],
  }};

  function botSvg(name, kind, tier, status, size = 34) {{
    let h = 2166136261 >>> 0;
    const seed = name + ':' + kind;
    for (let i = 0; i < seed.length; i++) h = Math.imul(h ^ seed.charCodeAt(i), 16777619) >>> 0;
    const [body, accent] = KIND_COLORS[kind] || ['#334155', '#94a3b8'];
    let r = '';
    if (kind === 'daemon-agent') {{
      r += `<rect x="2" y="0" width="1" height="1" fill="${{accent}}"/><rect x="5" y="0" width="1" height="1" fill="${{accent}}"/><rect x="3" y="1" width="2" height="1" fill="${{body}}"/>`;
    }} else if (kind === 'loop-agent') {{
      r += `<rect x="3" y="0" width="2" height="1" fill="${{accent}}"/><rect x="3.5" y="1" width="1" height="1" fill="${{body}}"/>`;
    }} else if (kind === 'active-subagent') {{
      r += `<rect x="2" y="0" width="1" height="1" fill="${{accent}}"/><rect x="3.5" y="0" width="1" height="1" fill="${{accent}}"/><rect x="5" y="0" width="1" height="1" fill="${{accent}}"/><rect x="2" y="1" width="4" height="1" fill="${{accent}}"/>`;
    }} else {{
      r += `<rect x="1" y="1" width="1" height="2" fill="${{accent}}"/><rect x="6" y="1" width="1" height="2" fill="${{accent}}"/>`;
    }}
    for (let row = 2; row < 7; row++) {{
      for (let col = 1; col < 4; col++) {{
        const bit = (h >>> ((row - 2) * 3 + (col - 1))) & 1;
        if (bit || (row >= 3 && row <= 5 && col >= 2)) {{
          r += `<rect x="${{col}}" y="${{row}}" width="1" height="1" fill="${{body}}"/><rect x="${{7 - col}}" y="${{row}}" width="1" height="1" fill="${{body}}"/>`;
        }}
      }}
    }}
    r += `<rect x="2" y="7" width="1" height="1" fill="${{accent}}"/><rect x="5" y="7" width="1" height="1" fill="${{accent}}"/>`;
    if (status === 'Dormant' || status === 'Disabled') {{
      r += `<rect x="2" y="4" width="1.2" height="0.45" fill="#fff"/><rect x="4.8" y="4" width="1.2" height="0.45" fill="#fff"/><text x="6.4" y="2.2" font-size="2.1" font-weight="800" fill="#94a3b8">z</text>`;
    }} else if (tier === 'S' || tier === 'A' || status === 'Running') {{
      r += `<rect x="2.1" y="3.5" width="1.1" height="1.1" rx="0.2" fill="#fff"/><rect x="4.8" y="3.5" width="1.1" height="1.1" rx="0.2" fill="#fff"/><rect x="3" y="5.3" width="2" height="0.5" rx="0.2" fill="#fff"/>`;
    }} else {{
      r += `<rect x="2.2" y="3.6" width="1" height="1" fill="#fff"/><rect x="4.8" y="3.6" width="1" height="1" fill="#fff"/><rect x="3.2" y="5.4" width="1.6" height="0.45" fill="#fff"/>`;
    }}
    return `<svg viewBox="0 0 8 8" width="${{size}}" height="${{size}}" shape-rendering="crispEdges" aria-hidden="true">${{r}}</svg>`;
  }}

  // Theme toggle
  const themeBtn = document.getElementById('theme-toggle');
  themeBtn.addEventListener('click', () => {{
    const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    themeBtn.textContent = next === 'dark' ? '라이트 모드' : '다크 모드';
  }});

  // Roster gallery
  const roster = document.getElementById('roster-grid');
  roster.innerHTML = DATA.live.map(a => `
    <button class="bot-tile" type="button" data-pick="${{esc(a.name)}}" title="${{esc(a.repo)}} · ${{esc(a.role)}}">
      <div>${{botSvg(a.name, a.kind, a.tier, a.status, 40)}}</div>
      <div class="bot-tile-name">${{esc(a.name)}}</div>
      <div class="bot-tile-sub">${{a.score}}점 · ${{esc(a.status)}}</div>
    </button>
  `).join('');
  roster.querySelectorAll('.bot-tile').forEach(btn => {{
    btn.addEventListener('click', () => {{
      state.tab = 'live';
      document.querySelectorAll('.tab').forEach(t => t.classList.toggle('active', t.dataset.tab === 'live'));
      const inp = document.getElementById('search-input');
      inp.value = btn.dataset.pick;
      state.q = btn.dataset.pick.toLowerCase();
      render();
      document.getElementById('stage').scrollIntoView({{ behavior: 'smooth', block: 'start' }});
    }});
  }});

  document.querySelectorAll('.tab').forEach(btn => {{
    btn.addEventListener('click', () => {{
      document.querySelectorAll('.tab').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      state.tab = btn.dataset.tab;
      render();
    }});
  }});
  document.getElementById('search-input').addEventListener('input', e => {{ state.q = e.target.value.trim().toLowerCase(); render(); }});
  document.getElementById('clear-search').addEventListener('click', () => {{ document.getElementById('search-input').value = ''; state.q = ''; render(); }});

  function renderLiveCard(a) {{
    const an = a.anatomy || {{}};
    const tools = (an.tools_mcps || []).join(', ') || '기본 도구';
    const warnHtml = (a.warnings && a.warnings.length)
      ? `<div class="warn-box"><ul>${{a.warnings.map(w => `<li>${{esc(w)}}</li>`).join('')}}</ul></div>`
      : '';
    const checks = (a.checks || []).map(c =>
      `<li><span class="st-${{c.status.toLowerCase()}}">${{esc(c.status)}}</span>${{esc(c.label)}} — ${{esc(c.detail)}}</li>`
    ).join('');
    const spawnBadge = a.spawns > 0 ? `<span class="pill pill-spawn">세션 스폰 ${{a.spawns}}회</span>` : '';
    const statusCls = (a.status === 'Running' || a.status === 'Active') ? 'pill pill-run' : 'pill';
    const kindCls = a.kind === 'daemon-agent' ? 'pill pill-daemon' : 'pill';
    return `
      <details class="ag-card ${{a.kind === 'daemon-agent' ? 'daemon-card' : ''}}">
        <summary>
          <div class="ag-head">
            <div class="ag-id">
              ${{botSvg(a.name, a.kind, a.tier, a.status, 30)}}
              <span class="tier tier-${{esc(a.tier)}}">${{esc(a.tier)}}</span>
              <span class="ag-name">${{esc(a.name)}}</span>
              <span class="${{kindCls}}">${{esc(a.kind_label)}}</span>
              <span class="${{statusCls}}">${{esc(a.status)}}</span>
              ${{spawnBadge}}
              <span class="pill">${{esc(a.machine)}}</span>
            </div>
            <div><strong style="font-size:1.15rem;">${{a.score}}</strong><span class="muted"> / 100</span></div>
          </div>
          <p class="ag-role">${{esc(a.role)}}</p>
          <div class="flow-bar">
            <span class="flow-node"><b>트리거</b>${{esc(an.trigger || '-')}}</span>
            <span class="flow-arrow">➔</span>
            <span class="flow-node"><b>엔진</b>${{esc(an.engine || '-')}}</span>
            <span class="flow-arrow">➔</span>
            <span class="flow-node"><b>도구·MCP</b>${{esc(tools)}}</span>
            <span class="flow-arrow">➔</span>
            <span class="flow-node"><b>계약</b>${{esc(an.contract || '-')}}</span>
          </div>
          ${{warnHtml}}
          ${{a.path ? `<div class="mono">${{esc(a.repo)}} · ${{esc(a.path)}}</div>` : `<div class="mono">${{esc(a.repo)}}</div>`}}
        </summary>
        <ul class="chk-list">${{checks}}</ul>
      </details>
    `;
  }}

  function render() {{
    const stage = document.getElementById('stage');
    const q = state.q;

    if (state.tab === 'live') {{
      const list = DATA.live.filter(a => !q || JSON.stringify(a).toLowerCase().includes(q));
      if (!list.length) {{ stage.innerHTML = '<p class="muted" style="text-align:center;padding:24px;">일치하는 실전 에이전트가 없습니다.</p>'; return; }}
      const daemons = list.filter(a => a.kind === 'daemon-agent');
      const loops = list.filter(a => a.kind === 'loop-agent');
      const subs = list.filter(a => a.kind === 'active-subagent');
      let out = '';
      if (daemons.length) out += `<h3 class="sec-title">상시 · 스케줄 데몬 에이전트 (${{daemons.length}})</h3>` + daemons.map(renderLiveCard).join('');
      if (loops.length) out += `<h3 class="sec-title">코드 루프 에이전트 (${{loops.length}})</h3>` + loops.map(renderLiveCard).join('');
      if (subs.length) out += `<h3 class="sec-title">실전 검증 서브에이전트 (${{subs.length}})</h3>` + subs.map(renderLiveCard).join('');
      stage.innerHTML = out;
    }} else if (state.tab === 'drafts') {{
      const list = DATA.drafts.filter(d => !q || (d.name + ' ' + d.repo + ' ' + d.reason).toLowerCase().includes(q));
      const byRepo = new Map();
      for (const d of list) {{
        if (!byRepo.has(d.repo)) byRepo.set(d.repo, []);
        byRepo.get(d.repo).push(d);
      }}
      stage.innerHTML = [...byRepo.entries()].sort((a, b) => b[1].length - a[1].length).map(([repo, items]) => `
        <details class="acc"${{q ? ' open' : ''}}>
          <summary><span>${{esc(repo)}} <span class="muted">(${{items.length}}개)</span></span><span class="muted" style="font-size:0.82rem;">정리 · 아카이브 검토</span></summary>
          <div class="acc-body">
            <table>
              <thead><tr><th>이름</th><th>사유</th><th>스폰</th><th>장비</th></tr></thead>
              <tbody>${{items.map(x => `<tr><td><strong>${{esc(x.name)}}</strong>${{x.path ? `<div class="mono">${{esc(x.path)}}</div>` : ''}}</td><td>${{esc(x.reason)}}</td><td>${{x.spawns}}회</td><td>${{esc(x.machine)}}</td></tr>`).join('')}}</tbody>
            </table>
          </div>
        </details>
      `).join('') || '<p class="muted" style="text-align:center;padding:24px;">정리 후보가 없습니다.</p>';
    }} else if (state.tab === 'infra') {{
      const list = DATA.infra.filter(x => !q || (x.name + ' ' + x.repo + ' ' + x.kind_label + ' ' + x.role).toLowerCase().includes(q));
      stage.innerHTML = `
        <table>
          <thead><tr><th>인프라 이름</th><th>구분</th><th>프로젝트</th><th>장비</th><th>설명</th></tr></thead>
          <tbody>${{list.map(x => `<tr><td><strong>${{esc(x.name)}}</strong>${{x.path ? `<div class="mono">${{esc(x.path)}}</div>` : ''}}</td><td><span class="pill">${{esc(x.kind_label)}}</span></td><td>${{esc(x.repo)}}</td><td>${{esc(x.machine)}}</td><td>${{esc(x.role)}}</td></tr>`).join('')}}</tbody>
        </table>
      `;
    }} else {{
      const archHtml = (DATA.archetypes || []).map(a => `
        <div style="margin-bottom:14px;">
          <div style="display:flex;justify-content:space-between;font-size:0.9rem;"><strong>${{esc(a.label)}}</strong><span class="muted">${{a.count}}개 · 평균 ${{a.avg_score}}점 (최고 ${{a.max_score}} / 최저 ${{a.min_score}})</span></div>
          <div class="bar-bg"><div class="bar-fill" style="width:${{Math.min(100, Math.round(a.avg_score))}}%"></div></div>
        </div>
      `).join('');
      const machHtml = (DATA.machines || []).map(m => `
        <tr><td><strong>${{esc(m.machine)}}</strong></td><td>${{m.live_count}}개</td><td>${{m.daemon_count}}개</td><td>${{m.loop_count}}개</td><td>${{m.subagent_count}}개</td><td><strong>${{m.avg_score}}</strong></td></tr>
      `).join('');
      stage.innerHTML = `
        <h3 class="sec-title">바텀업 아키타입 분포 (실전 에이전트 기준)</h3>
        ${{archHtml}}
        <h3 class="sec-title" style="margin-top:24px;">장비별 실전 에이전트 비교</h3>
        <table>
          <thead><tr><th>장비</th><th>실전 합계</th><th>상시 데몬</th><th>코드 루프</th><th>실전 서브</th><th>평균 점수</th></tr></thead>
          <tbody>${{machHtml}}</tbody>
        </table>
      `;
    }}
  }}

  render();
}})();
</script>
</body>
</html>
"""


def render_report_md(audit: dict[str, Any]) -> str:
    s = audit["summary"]
    rel = s["relative"]
    lines = [
        "# agent-doctor v5.0 실전 에이전트 심층 진단 리포트",
        "",
        f"- 스캔 장비: {', '.join(m.get('label', 'unknown') for m in audit.get('machines', [audit.get('machine', {})]))}",
        f"- 실전 에이전트: **{s['live_agents_count']}개** (상시 데몬 **{s['daemon_agents_count']}** · 코드 루프 **{s['loop_agents_count']}** · 실전 서브에이전트 **{s['active_subagents_count']}**)",
        f"- 분리 보관: 정리 후보(일회용·비활성) **{s['archived_drafts_count']}개** · 하네스/도구 인프라(MCP·훅) **{s['supporting_infra_count']}개**",
        f"- 종합 절대점수: **{s['overall_score']} / 100 (Tier {s['overall_tier']})** (홈 하네스 보너스 +{s['home_ecosystem_bonus']})",
        f"- 상대점수: 전체 **상위 {rel['overall_top_percent']}%** / 주력 유형({s['primary_archetype_label']}) 내 **상위 {rel['archetype_top_percent']}%**",
        "",
        "## 1. 5축 점수 (실전 에이전트 가중 평균)",
        "",
        "| 축 | 점수 (20점 만점) |",
        "| --- | ---: |",
    ]
    for k, label in AXIS_LABELS:
        lines.append(f"| {label} | {s['overall_axes'].get(k, 0.0)} |")

    lines.extend(["", "## 2. 상시 · 스케줄 데몬 에이전트 심층 진단", "", "| 데몬 | 장비 | 점수 | 상태 | 트리거 | 엔진 | 연결 도구·MCP | 처방 경고 |", "| --- | --- | ---: | --- | --- | --- | --- | --- |"])
    for ag in audit.get("live_agents", []):
        if ag["kind"] != "daemon-agent":
            continue
        an = ag.get("anatomy", {})
        tools = ", ".join(an.get("tools_mcps", [])) or "-"
        warns = " / ".join(ag.get("doctor_warnings", [])) or "양호"
        lines.append(
            f"| `{ag['agent_name']}` | {ag['source_machine']} | {ag['score']['total']} | {ag['usage_status']} | {an.get('trigger', '-')} | {an.get('engine', '-')} | {tools} | {warns} |"
        )

    lines.extend(["", "## 3. 코드 루프 & 실전 서브에이전트", "", "| 에이전트 | 프로젝트 | 구분 | 점수 | 등급 | 상태 | 스폰 | 처방 경고 |", "| --- | --- | --- | ---: | :---: | --- | ---: | --- |"])
    for ag in audit.get("live_agents", []):
        if ag["kind"] == "daemon-agent":
            continue
        warns = " / ".join(ag.get("doctor_warnings", [])[:2]) or "양호"
        lines.append(
            f"| `{ag['agent_name']}` | {ag['repo_name']} | {ag['kind_label']} | {ag['score']['total']} | {ag['score']['tier']} | {ag['usage_status']} | {ag['spawn_count']}회 | {warns} |"
        )

    lines.extend(["", f"## 4. 정리 후보 · 일회용 초안 ({s['archived_drafts_count']}개)", ""])
    by_repo_d: dict[str, list[str]] = {}
    for d in audit.get("archived_drafts", []):
        by_repo_d.setdefault(d["repo_name"], []).append(d["agent_name"])
    for r, names in sorted(by_repo_d.items(), key=lambda x: (-len(x[1]), x[0])):
        lines.append(f"- **{r}** ({len(names)}개): {', '.join(names[:8])}{' 외' if len(names) > 8 else ''}")

    lines.extend(["", f"## 5. 하네스 · 도구 인프라 ({s['supporting_infra_count']}개 — 에이전트 점수 제외)", ""])
    mcp_cnt = sum(1 for x in audit.get("supporting_infra", []) if x["kind"] == "mcp-server")
    hook_cnt = sum(1 for x in audit.get("supporting_infra", []) if x["kind"] == "hook-mod")
    lines.append(f"- MCP 서버: {mcp_cnt}개 · 실행형 훅/모드: {hook_cnt}개")

    return "\n".join(lines) + "\n"


def render_share_card_svg(nda_audit: dict[str, Any]) -> str:
    s = nda_audit["summary"]
    rel = s["relative"]
    mascot = _bot_avatar_svg(s["primary_archetype"], "daemon-agent", s["overall_tier"], "Running", size=88)
    mascot_inner = mascot.split(">", 1)[1].rsplit("</svg>", 1)[0]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="640" height="220" viewBox="0 0 640 220" role="img" aria-label="agent-doctor score card">
  <rect width="640" height="220" rx="16" fill="#ffffff" stroke="#e2e8f0" stroke-width="2"/>
  <rect x="0" y="0" width="8" height="220" rx="4" fill="#1d4ed8"/>
  <text x="34" y="42" fill="#1d4ed8" font-family="-apple-system,Segoe UI,sans-serif" font-size="14" font-weight="700">AGENT-DOCTOR v5 · NDA VERIFIED PROFILE</text>
  <text x="34" y="108" fill="#0f172a" font-family="-apple-system,Segoe UI,sans-serif" font-size="56" font-weight="800">{s['overall_score']}</text>
  <text x="164" y="108" fill="#475569" font-family="-apple-system,Segoe UI,sans-serif" font-size="22" font-weight="600">/100 · Tier {html.escape(s['overall_tier'])}</text>
  <text x="34" y="148" fill="#0f172a" font-family="-apple-system,Segoe UI,sans-serif" font-size="15.5" font-weight="600">Live: {s['live_agents_count']} agents ({s['daemon_agents_count']} daemons · {s['loop_agents_count']} loops · {s['active_subagents_count']} subagents)</text>
  <text x="34" y="178" fill="#475569" font-family="-apple-system,Segoe UI,sans-serif" font-size="14">Overall Top {rel['overall_top_percent']}% · {html.escape(s['primary_archetype_label'])} Top {rel['archetype_top_percent']}%</text>
  <g transform="translate(508, 48) scale(11)" shape-rendering="crispEdges">{mascot_inner}</g>
  <text x="608" y="198" text-anchor="end" fill="#64748b" font-family="-apple-system,Segoe UI,sans-serif" font-size="12">100% Local Audit · Zero Code Uploaded</text>
</svg>
"""
